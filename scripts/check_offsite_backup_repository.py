"""Check the encrypted Restic repository and confirm a recent RescueIQ snapshot exists."""
from __future__ import annotations

import json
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

from alerts import send_alert

LOG = logging.getLogger("rescueiq.offsite_backup_check")
REMOTE_SCHEMES = ("s3:", "sftp:", "rest:", "b2:", "azure:", "gs:", "swift:", "rclone:")


def main() -> int:
    repository = os.environ.get("RESTIC_REPOSITORY", "").strip()
    password_file = Path(os.environ.get("RESTIC_PASSWORD_FILE", "")).expanduser()
    if not repository.startswith(REMOTE_SCHEMES):
        raise ValueError("RESTIC_REPOSITORY must identify an approved remote repository.")
    if not password_file.is_absolute() or password_file.is_symlink() or not password_file.is_file():
        raise ValueError("RESTIC_PASSWORD_FILE must reference a regular non-symlink file.")
    if os.name == "posix" and stat.S_IMODE(password_file.stat().st_mode) & 0o077:
        raise PermissionError("Restic password file must not be accessible by group or other users.")
    restic = shutil.which("restic")
    if not restic:
        raise RuntimeError("Restic is not installed on the backup host.")

    env = os.environ.copy()
    env["RESTIC_REPOSITORY"] = repository
    env["RESTIC_PASSWORD_FILE"] = str(password_file.resolve())
    env.setdefault("RESTIC_CACHE_DIR", "/var/lib/rescueiq-restic/cache")
    checked = subprocess.run(
        [restic, "check"], env=env, capture_output=True, text=True,
        timeout=7200, check=False,
    )
    if checked.returncode:
        LOG.error("Restic repository integrity check failed (exit code %s).", checked.returncode)
        send_alert("RescueIQ off-site backup repository integrity check failed. Inspect the restricted backup-host journal.",
                   key="offsite-backup:integrity-failed", wait=True)
        return checked.returncode or 1

    snapshots = subprocess.run(
        [restic, "snapshots", "--json", "--tag", "rescueiq"],
        env=env, capture_output=True, text=True, timeout=300, check=False,
    )
    if snapshots.returncode:
        raise RuntimeError("Restic could not list RescueIQ snapshots.")
    records = json.loads(snapshots.stdout or "[]")
    if not isinstance(records, list) or not records:
        raise RuntimeError("No RescueIQ snapshots exist in the remote repository.")
    times = []
    for item in records:
        if not isinstance(item, dict) or not isinstance(item.get("time"), str):
            continue
        stamp = datetime.fromisoformat(item["time"].replace("Z", "+00:00"))
        if stamp.tzinfo is not None:
            times.append(stamp.astimezone(timezone.utc))
    if not times:
        raise RuntimeError("Remote RescueIQ snapshots have no valid timestamp.")
    raw_max_age = os.environ.get("RESCUEIQ_BACKUP_MAX_AGE_SECONDS", "86400").strip()
    if not raw_max_age.isascii() or not raw_max_age.isdecimal() or not 3600 <= int(raw_max_age) <= 604800:
        raise ValueError("RESCUEIQ_BACKUP_MAX_AGE_SECONDS must be between 3600 and 604800.")
    age = (datetime.now(timezone.utc) - max(times)).total_seconds()
    if age < -300 or age > int(raw_max_age):
        raise RuntimeError("The newest remote RescueIQ snapshot is stale or future-dated.")
    LOG.info("Restic repository check passed; a recent RescueIQ snapshot is present.")
    return 0


if __name__ == "__main__":
    logging.basicConfig(
        level=os.environ.get("RESCUEIQ_BACKUP_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        raise SystemExit(main())
    except Exception as exc:
        LOG.exception("Off-site repository verification did not complete: %s", type(exc).__name__)
        send_alert("RescueIQ off-site backup repository verification could not complete. Inspect the restricted backup-host journal.",
                   key="offsite-backup:integrity-failed", wait=True)
        raise SystemExit(2)
