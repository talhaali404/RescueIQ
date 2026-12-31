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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.verify_backups import verify_backup  # noqa: E402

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
    backup_root = backup_root.resolve()
    try:
        backup_root.relative_to(ROOT.resolve())
    except ValueError:
        pass
    else:
        raise ValueError("Backup directory must be outside the repository.")
    if backup_root.is_symlink() or not backup_root.is_dir():
        raise ValueError("Backup directory must be an existing regular directory.")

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
        raise SystemExit(2)
