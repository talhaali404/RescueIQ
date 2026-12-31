"""Cloud Run Job: verify-aware retention for encrypted RescueIQ backups."""
from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone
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


def _acquire_operation_lock(bucket, project_ref: str, backup_id: str, operation: str):
    lock = bucket.blob(f"operation-locks/{project_ref}/{backup_id}.json")
    payload = json.dumps({
        "operation": operation,
        "backup_id": backup_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "lease_expires_at": (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat(),
    }).encode("utf-8")
    try:
        lock.upload_from_string(payload, content_type="application/json", if_generation_match=0)
        lock.reload()
        return lock, lock.generation
    except Exception:
        try:
            lock.reload()
            record = json.loads(lock.download_as_bytes().decode("utf-8"))
            expiry = _timestamp(record["lease_expires_at"])
        except Exception:
            return None
        if expiry > datetime.now(timezone.utc):
            return None
        try:
            lock.delete(if_generation_match=lock.generation)
            lock.upload_from_string(payload, content_type="application/json", if_generation_match=0)
            lock.reload()
            return lock, lock.generation
        except Exception:
            return None


def _release_operation_lock(lock, generation) -> None:
    if lock is None:
        return
    try:
        lock.delete(if_generation_match=generation)
    except NotFound:
        pass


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




def _daily_backup_running(bucket, project_ref: str) -> bool:
    lock = bucket.blob(f"locks/{project_ref}/daily.json")
    try:
        lock.reload()
        record = json.loads(lock.download_as_bytes().decode("utf-8"))
        expiry = _timestamp(record["lease_expires_at"])
        return expiry > datetime.now(timezone.utc)
    except NotFound:
        return False
    except Exception:
        # A malformed or unreadable global lock is not permission to clean up.
        return True


def _cleanup_unmarked_artifacts(bucket, project_ref: str, max_age_days: int) -> int:
    if _daily_backup_running(bucket, project_ref):
        LOG.info("Skipping orphan cleanup while the daily backup lease is active.")
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    removed = 0
    for listed_blob in bucket.list_blobs(prefix=f"rescueiq/{project_ref}/"):
        if not listed_blob.name.endswith(".rqb") or not listed_blob.time_created:
            continue
        if listed_blob.time_created > cutoff:
            continue
        backup_id = Path(listed_blob.name).stem
        marker = bucket.blob(f"valid/{project_ref}/{backup_id}.json")
        if marker.exists():
            continue
        operation_lock = _acquire_operation_lock(bucket, project_ref, backup_id, "orphan-cleanup")
        if operation_lock is None:
            continue
        lock_blob, lock_generation = operation_lock
        try:
            artifact = bucket.blob(listed_blob.name)
            artifact.reload()
            if artifact.generation != listed_blob.generation or marker.exists():
                continue
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            audit_base = {
                "backup_id": backup_id,
                "source_project_ref": project_ref,
                "object_name": artifact.name,
                "object_generation": str(artifact.generation),
                "object_created_at": artifact.time_created.isoformat() if artifact.time_created else None,
                "reason": "No VALID marker after configured orphan grace period.",
            }
            intent = bucket.blob(f"orphan-audit/{project_ref}/{stamp}/{backup_id}.intent.json")
            intent.upload_from_string(
                json.dumps({"action": "ORPHAN_DELETE_INTENT", **audit_base}, sort_keys=True, separators=(",", ":")),
                content_type="application/json",
                if_generation_match=0,
            )
            artifact.delete(if_generation_match=artifact.generation)
            confirmed = bucket.blob(f"orphan-audit/{project_ref}/{stamp}/{backup_id}.confirmed.json")
            confirmed.upload_from_string(
                json.dumps({
                    "action": "ORPHAN_DELETE_CONFIRMED",
                    **audit_base,
                    "deleted_at": datetime.now(timezone.utc).isoformat(),
                }, sort_keys=True, separators=(",", ":")),
                content_type="application/json",
                if_generation_match=0,
            )
            removed += 1
            LOG.info("Removed unmarked cloud backup artifact backup_id=%s", backup_id)
        finally:
            _release_operation_lock(lock_blob, lock_generation)
    return removed


def main() -> None:
    project_ref = required("RESCUEIQ_BACKUP_SOURCE_PROJECT_REF")
    bucket = storage.Client().bucket(required("RESCUEIQ_BACKUP_GCS_BUCKET"))
    try:
        daily_keep = int(os.environ.get("RESCUEIQ_RETENTION_DAILY_KEEP", "7"))
        weekly_keep = int(os.environ.get("RESCUEIQ_RETENTION_WEEKLY_KEEP", "4"))
        monthly_keep = int(os.environ.get("RESCUEIQ_RETENTION_MONTHLY_KEEP", "12"))
        max_age_days = int(os.environ.get("RESCUEIQ_RETENTION_MAX_AGE_DAYS", "400"))
        orphan_max_age_days = int(os.environ.get("RESCUEIQ_BACKUP_ORPHAN_MAX_AGE_DAYS", "7"))
    except ValueError as exc:
        raise BackupFailure("Cloud backup retention configuration is invalid.") from exc
    if not 1 <= daily_keep <= 90 or not 1 <= weekly_keep <= 52 or not 1 <= monthly_keep <= 36 or not 30 <= max_age_days <= 3650 or not 1 <= orphan_max_age_days <= 3650:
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

    dated_markers = []
    for record in markers:
        try:
            _timestamp(record["verified_at"])
        except Exception:
            LOG.warning("Preserving marker with invalid timestamp: %s", record.get("_marker_name"))
            continue
        dated_markers.append(record)
    if not dated_markers:
        LOG.error("No validly dated backup markers; all artifacts preserved.")
        return
    ordered = sorted(dated_markers, key=lambda item: _timestamp(item["verified_at"]), reverse=True)
    # The backup job already read-back/decrypted every artifact before writing
    # its VALID marker. Re-authenticate the newest recovery point (and fall back
    # through older points if necessary) before allowing any retention deletion.
    # This avoids downloading every multi-gigabyte backup on every retention run.
    protected_id = None
    kms_client = kms.KeyManagementServiceClient()
    for record in ordered:
        with tempfile.TemporaryDirectory(prefix="rescueiq-retention-verify-") as temp:
            if _verify_record(bucket, record, project_ref, kms_client, Path(temp)):
                protected_id = record["backup_id"]
                break
    if protected_id is None:
        LOG.error("No recoverable backup passed verification; all backups preserved.")
        return
    keep = _retention_set(dated_markers, daily_keep, weekly_keep, monthly_keep, max_age_days)
    keep.add(protected_id)
    candidates = [item for item in dated_markers if item["backup_id"] not in keep]
    if not candidates:
        orphaned = _cleanup_unmarked_artifacts(bucket, project_ref, orphan_max_age_days)
        LOG.info("Retention complete; no verified backup eligible for deletion; unmarked_removed=%s", orphaned)
        return

    deleted = 0
    for record in candidates:
        backup_id = record["backup_id"]
        operation_lock = _acquire_operation_lock(bucket, project_ref, backup_id, "retention")
        if operation_lock is None:
            LOG.info("Preserving backup with active operation lock: %s", backup_id)
            continue
        lock_blob, lock_generation = operation_lock
        try:
            object_blob = bucket.blob(record["object_name"])
            marker_blob = bucket.blob(record["_marker_name"])
            try:
                object_blob.reload()
                marker_blob.reload()
                current_marker = json.loads(marker_blob.download_as_bytes().decode("utf-8"))
                if (str(object_blob.generation) != str(record["object_generation"])
                        or str(marker_blob.generation) != str(record["_marker_generation"])
                        or current_marker.get("status") != "VALID"
                        or current_marker.get("backup_id") != backup_id
                        or current_marker.get("source_project_ref") != project_ref
                        or current_marker.get("encrypted_sha256") != record.get("encrypted_sha256")):
                    LOG.warning("Preserving backup with changed marker/object identity: %s", backup_id)
                    continue
            except Exception:
                LOG.exception("Could not revalidate backup identity; preserving %s", backup_id)
                continue
            audit_base = {
                "backup_id": backup_id,
                "source_project_ref": project_ref,
                "object_name": record["object_name"],
                "object_generation": str(record["object_generation"]),
                "encrypted_sha256": record["encrypted_sha256"],
                "policy": {
                    "daily_keep": daily_keep,
                    "weekly_keep": weekly_keep,
                    "monthly_keep": monthly_keep,
                    "max_age_days": max_age_days,
                },
            }
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            intent_blob = bucket.blob(f"retention-audit/{project_ref}/{stamp}/{backup_id}.intent.json")
            intent_blob.upload_from_string(
                json.dumps({"action": "RETENTION_DELETE_INTENT", **audit_base}, sort_keys=True, separators=(",", ":")),
                content_type="application/json",
                if_generation_match=0,
            )
            object_blob.delete(if_generation_match=int(record["object_generation"]))
            marker_blob.delete(if_generation_match=int(record["_marker_generation"]))
            confirmation_blob = bucket.blob(f"retention-audit/{project_ref}/{stamp}/{backup_id}.confirmed.json")
            confirmation_blob.upload_from_string(
                json.dumps({
                    "action": "RETENTION_DELETE_CONFIRMED",
                    **audit_base,
                    "deleted_at": datetime.now(timezone.utc).isoformat(),
                }, sort_keys=True, separators=(",", ":")),
                content_type="application/json",
                if_generation_match=0,
            )
            deleted += 1
            LOG.info("Deleted expired verified backup_id=%s", backup_id)
        finally:
            _release_operation_lock(lock_blob, lock_generation)
    orphaned = _cleanup_unmarked_artifacts(bucket, project_ref, orphan_max_age_days)
    LOG.info("Retention complete; recoverable_backups=%s deleted=%s unmarked_removed=%s", len(verified), deleted, orphaned)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        LOG.exception("Cloud backup retention failed.")
        raise
