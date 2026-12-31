"""Verify and replicate the latest completed RescueIQ backup to encrypted Restic storage.

This script never initializes, forgets, prunes or deletes a remote repository.
Restic encrypts repository data using the operator-managed password file.
"""
from __future__ import annotations

import logging
import os
import shutil
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.verify_backups import verify_backup  # noqa: E402
from alerts import send_alert  # noqa: E402

LOG = logging.getLogger("rescueiq.offsite_backup")
REMOTE_SCHEMES = ("s3:", "sftp:", "rest:", "b2:", "azure:", "gs:", "swift:", "rclone:")


def main() -> int:
    backup_root = Path(os.environ.get("RESCUEIQ_BACKUP_DIR", "")).expanduser()
    repository = os.environ.get("RESTIC_REPOSITORY", "").strip()
    password_file = Path(os.environ.get("RESTIC_PASSWORD_FILE", "")).expanduser()
    if not backup_root.is_absolute() or not repository.startswith(REMOTE_SCHEMES):
        raise ValueError("Configure an absolute local backup directory and a remote Restic repository.")
    if not password_file.is_absolute() or password_file.is_symlink() or not password_file.is_file():
        raise ValueError("RESTIC_PASSWORD_FILE must reference an existing regular non-symlink file.")
    if os.name == "posix" and stat.S_IMODE(password_file.stat().st_mode) & 0o077:
        raise PermissionError("Restic password file must not be accessible by group or other users.")
    if backup_root.is_symlink() or not backup_root.is_dir():
        raise ValueError("Backup directory must be an existing regular non-symlink directory.")
    backup_root = backup_root.resolve()
    try:
        backup_root.relative_to(ROOT.resolve())
    except ValueError:
        pass
    else:
        raise ValueError("Backup directory must be outside the repository.")
    if not backup_root.is_dir():
        raise ValueError("Backup directory must be an existing directory.")

    restic = shutil.which("restic")
    if not restic:
        raise RuntimeError("Restic is not installed; install a supported Restic release on the backup host.")

    candidates = sorted(
        (item for item in backup_root.iterdir()
         if item.is_dir() and not item.is_symlink()
         and (item / "manifest.json").is_file()
         and not (item / "manifest.json").is_symlink()),
        key=lambda item: item.name,
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError("No completed local RescueIQ backup with a manifest was found.")
    latest = candidates[0]
    manifest = latest / "manifest.json"
    import json
    metadata = json.loads(manifest.read_text(encoding="utf-8"))
    created_at = metadata.get("created_at_utc") if isinstance(metadata, dict) else None
    if not isinstance(created_at, str):
        raise ValueError("Latest backup manifest has no valid creation timestamp.")
    created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    if created.tzinfo is None:
        raise ValueError("Latest backup manifest timestamp must include a timezone.")
    raw_max_age = os.environ.get("RESCUEIQ_BACKUP_MAX_AGE_SECONDS", "86400").strip()
    if not raw_max_age.isascii() or not raw_max_age.isdecimal() or not 3600 <= int(raw_max_age) <= 604800:
        raise ValueError("RESCUEIQ_BACKUP_MAX_AGE_SECONDS must be between 3600 and 604800.")
    age = (datetime.now(timezone.utc) - created.astimezone(timezone.utc)).total_seconds()
    if age < -300 or age > int(raw_max_age):
        raise RuntimeError("Latest local backup is stale or has a future timestamp.")
    verified_files = verify_backup(latest)
    if not verified_files:
        raise RuntimeError("The latest backup did not contain verified database files.")

    env = os.environ.copy()
    env["RESTIC_REPOSITORY"] = repository
    env["RESTIC_PASSWORD_FILE"] = str(password_file.resolve())
    env.setdefault("RESTIC_CACHE_DIR", "/var/lib/rescueiq-restic/cache")
    command = [
        restic, "backup", "--tag", "rescueiq", "--host", "rescueiq-backup",
        "--json", str(latest),
    ]
    completed = subprocess.run(
        command, env=env, capture_output=True, text=True, timeout=7200, check=False
    )
    if completed.returncode:
        # Do not print remote URLs, credentials or raw provider output.
        LOG.error("Restic replication failed (exit code %s). Inspect restricted service logs.", completed.returncode)
        send_alert("RescueIQ encrypted off-site backup replication failed. Inspect the restricted backup-host journal.",
                   key="offsite-backup:failed", wait=True)
        return completed.returncode or 1

    LOG.info("Verified local backup %s replicated to the encrypted remote repository (%s files).",
             latest.name, len(verified_files))
    return 0


if __name__ == "__main__":
    logging.basicConfig(
        level=os.environ.get("RESCUEIQ_BACKUP_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        raise SystemExit(main())
    except Exception as exc:
        LOG.exception("Off-site backup replication did not complete: %s", type(exc).__name__)
        send_alert("RescueIQ encrypted off-site backup replication could not complete. Inspect the restricted backup-host journal.",
                   key="offsite-backup:failed", wait=True)
        raise SystemExit(2)
