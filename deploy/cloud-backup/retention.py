"""Cloud Run Job: verify-aware retention for encrypted RescueIQ backups."""
from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from google.cloud import kms, storage
from google.api_core.exceptions import NotFound

from main import BackupFailure, required, sha256_file, verify_artifact

LOG = logging.getLogger("rescueiq.cloud_retention")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timezone is required")
    return parsed.astimezone(timezone.utc)


def _restore_is_active(bucket, project_ref: str, backup_id: str) -> bool:
    lock = bucket.blob(f"restore-locks/{project_ref}/{backup_id}.json")
    if not lock.exists():
        return False
    try:
        record = json.loads(lock.download_as_bytes().decode("utf-8"))
        expires = _timestamp(record["lease_expires_at"])
    except Exception:
        # A malformed lock is not permission to delete a recovery point.
        return True
    if expires > datetime.now(timezone.utc):
        return True
    return True  # Expired locks are reclaimed by the restore workflow, not retention.


def _verify_record(bucket, record: dict, project_ref: str, kms_client, work: Path) -> bool:
    object_name = record.get("object_name")
    if not isinstance(object_name, str) or not object_name.startswith(f"rescueiq/{project_ref}/"):
        return False
    blob = bucket.blob(object_name)
    try:
        blob.reload()
    except NotFound:
        return False
    if str(blob.generation) != str(record.get("object_generation")):
        return False
    encrypted = work / f"{record.get('backup_id')}.rqb"
    try:
        blob.download_to_filename(str(encrypted), if_generation_match=blob.generation, checksum="crc32c")
        if not record.get("encrypted_sha256") or sha256_file(encrypted) != record["encrypted_sha256"]:
            return False
        manifest = verify_artifact(encrypted, kms_client, project_ref, work)
        return manifest.get("backup_id") == record.get("backup_id")
    except Exception:
        LOG.exception("Backup verification failed; preserving backup_id=%s", record.get("backup_id"))
        return False


def _retention_set(records: list[dict], daily_keep: int, weekly_keep: int,
                   monthly_keep: int, max_age_days: int) -> set[str]:
    if not records:
        return set()
    ordered = sorted(records, key=lambda item: _timestamp(item["verified_at"]), reverse=True)
    keep = {ordered[0]["backup_id"]}  # Always protect the newest recoverable backup.
    keep.update(item["backup_id"] for item in ordered[:daily_keep])

    now = datetime.now(timezone.utc)
    weekly = {}
    monthly = {}
    for item in ordered:
        stamp = _timestamp(item["verified_at"])
        age_days = (now - stamp).total_seconds() / 86400
        if age_days > max_age_days:
            continue
        iso = stamp.isocalendar()
        week_key = (iso.year, iso.week)
        month_key = (stamp.year, stamp.month)
        weekly.setdefault(week_key, item)
        monthly.setdefault(month_key, item)
    for _, item in sorted(weekly.items(), key=lambda pair: _timestamp(pair[1]["verified_at"]), reverse=True)[:weekly_keep]:
        keep.add(item["backup_id"])
    for _, item in sorted(monthly.items(), key=lambda pair: _timestamp(pair[1]["verified_at"]), reverse=True)[:monthly_keep]:
        keep.add(item["backup_id"])
    return keep


def main() -> None:
    project_ref = required("RESCUEIQ_BACKUP_SOURCE_PROJECT_REF")
    bucket = storage.Client().bucket(required("RESCUEIQ_BACKUP_GCS_BUCKET"))
    try:
        daily_keep = int(os.environ.get("RESCUEIQ_RETENTION_DAILY_KEEP", "7"))
        weekly_keep = int(os.environ.get("RESCUEIQ_RETENTION_WEEKLY_KEEP", "4"))
        monthly_keep = int(os.environ.get("RESCUEIQ_RETENTION_MONTHLY_KEEP", "12"))
        max_age_days = int(os.environ.get("RESCUEIQ_RETENTION_MAX_AGE_DAYS", "400"))
    except ValueError as exc:
        raise BackupFailure("Cloud backup retention configuration is invalid.") from exc
    if not 1 <= daily_keep <= 90 or not 1 <= weekly_keep <= 52 or not 1 <= monthly_keep <= 36 or not 30 <= max_age_days <= 3650:
        raise BackupFailure("Cloud backup retention values are outside their allowed bounds.")

    markers = []
    for marker_blob in bucket.list_blobs(prefix=f"valid/{project_ref}/"):
        try:
            record = json.loads(marker_blob.download_as_bytes().decode("utf-8"))
            if record.get("status") != "VALID" or record.get("source_project_ref") != project_ref:
                continue
            if not isinstance(record.get("backup_id"), str) or not record.get("verified_at"):
                continue
            record["_marker_name"] = marker_blob.name
            record["_marker_generation"] = marker_blob.generation
            markers.append(record)
        except Exception:
            LOG.exception("Malformed backup marker preserved: %s", marker_blob.name)

    if not markers:
        LOG.warning("No VALID backup markers found; retention made no deletions.")
        return

    verified = []
    kms_client = kms.KeyManagementServiceClient()
    with tempfile.TemporaryDirectory(prefix="rescueiq-retention-verify-") as temp:
        work = Path(temp)
        for record in markers:
            try:
                _timestamp(record["verified_at"])
            except Exception:
                continue
            if _verify_record(bucket, record, project_ref, kms_client, work):
                verified.append(record)

    if not verified:
        LOG.error("No recoverable backup passed verification; all backups preserved.")
        return
    keep = _retention_set(verified, daily_keep, weekly_keep, monthly_keep, max_age_days)
    candidates = [item for item in verified if item["backup_id"] not in keep]
    if not candidates:
        LOG.info("Retention complete; no verified backup is eligible for deletion.")
        return

    deleted = 0
    for record in candidates:
        backup_id = record["backup_id"]
        if _restore_is_active(bucket, project_ref, backup_id):
            LOG.info("Preserving backup with restore lock: %s", backup_id)
            continue
        object_blob = bucket.blob(record["object_name"])
        marker_blob = bucket.blob(record["_marker_name"])
        audit = {
            "action": "RETENTION_DELETE",
            "backup_id": backup_id,
            "source_project_ref": project_ref,
            "object_name": record["object_name"],
            "object_generation": str(record["object_generation"]),
            "encrypted_sha256": record["encrypted_sha256"],
            "deleted_at": datetime.now(timezone.utc).isoformat(),
            "policy": {
                "daily_keep": daily_keep,
                "weekly_keep": weekly_keep,
                "monthly_keep": monthly_keep,
                "max_age_days": max_age_days,
            },
        }
        audit_blob = bucket.blob(
            f"retention-audit/{project_ref}/{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}/{backup_id}.json"
        )
        audit_blob.upload_from_string(
            json.dumps(audit, sort_keys=True, separators=(",", ":")),
            content_type="application/json",
            if_generation_match=0,
        )
        object_blob.delete(if_generation_match=int(record["object_generation"]))
        marker_blob.delete(if_generation_match=int(record["_marker_generation"]))
        deleted += 1
        LOG.info("Deleted expired verified backup_id=%s", backup_id)
    LOG.info("Retention complete; recoverable_backups=%s deleted=%s", len(verified), deleted)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        LOG.exception("Cloud backup retention failed.")
        raise
