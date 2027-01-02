"""Cloud Run Job: replicate verified encrypted backups to a separate GCS project."""
from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from google.cloud import storage
from google.api_core.exceptions import NotFound, PreconditionFailed

from main import BackupFailure, required, sha256_file

LOG = logging.getLogger("rescueiq.cloud_replication")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")


def _replication_operation_lock(bucket, project_ref: str, backup_id: str):
    lock = bucket.blob(f"operation-locks/{project_ref}/{backup_id}.json")
    payload = json.dumps({
        "operation": "replication",
        "backup_id": backup_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "lease_expires_at": (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat(),
    }).encode("utf-8")
    try:
        lock.upload_from_string(payload, content_type="application/json", if_generation_match=0)
        lock.reload()
        return lock, lock.generation
    except PreconditionFailed:
        lock.reload()
        try:
            record = json.loads(lock.download_as_bytes().decode("utf-8"))
            expiry = datetime.fromisoformat(record["lease_expires_at"])
            if expiry.tzinfo is None or expiry > datetime.now(timezone.utc):
                return None
        except Exception:
            return None
        lock.delete(if_generation_match=lock.generation)
        lock.upload_from_string(payload, content_type="application/json", if_generation_match=0)
        lock.reload()
        return lock, lock.generation


def _release_lock(lock, generation) -> None:
    try:
        lock.delete(if_generation_match=generation)
    except NotFound:
        pass


def main() -> None:
    project_ref = required("RESCUEIQ_BACKUP_SOURCE_PROJECT_REF")
    source_name = required("RESCUEIQ_BACKUP_GCS_BUCKET")
    replica_name = required("RESCUEIQ_BACKUP_REPLICA_GCS_BUCKET")
    if source_name == replica_name:
        raise BackupFailure("Primary and replica backup buckets must be different.")
    client = storage.Client()
    source_bucket = client.bucket(source_name)
    replica_bucket = client.bucket(replica_name)
    # A different bucket name is not sufficient for disaster independence:
    # both buckets must be owned by distinct GCP projects.
    try:
        source_bucket.reload()
        replica_bucket.reload()
        source_project_number = str(source_bucket.project_number or "")
        replica_project_number = str(replica_bucket.project_number or "")
    except Exception as exc:
        raise BackupFailure("Could not verify primary and replica bucket project ownership.") from exc
    if (not source_project_number or not replica_project_number
            or source_project_number == replica_project_number):
        raise BackupFailure("Primary and replica backup buckets must belong to independently administered GCP projects.")
    markers = source_bucket.list_blobs(prefix=f"valid/{project_ref}/")
    replicated = 0
    skipped = 0

    with tempfile.TemporaryDirectory(prefix="rescueiq-cloud-replication-") as temp:
        work = Path(temp)
        for source_marker in markers:
            try:
                record = json.loads(source_marker.download_as_bytes().decode("utf-8"))
                backup_id = record.get("backup_id")
                object_name = record.get("object_name")
                if record.get("status") != "VALID" or record.get("source_project_ref") != project_ref:
                    skipped += 1
                    continue
                if not isinstance(backup_id, str) or not isinstance(object_name, str):
                    skipped += 1
                    continue
                if not object_name.startswith(f"rescueiq/{project_ref}/"):
                    skipped += 1
                    continue
                lock = _replication_operation_lock(source_bucket, project_ref, backup_id)
                if lock is None:
                    skipped += 1
                    continue
                lock_blob, lock_generation = lock
                replica_lock = _replication_operation_lock(replica_bucket, project_ref, backup_id)
                if replica_lock is None:
                    _release_lock(lock_blob, lock_generation)
                    skipped += 1
                    continue
                replica_lock_blob, replica_lock_generation = replica_lock
                try:
                    source_blob = source_bucket.blob(object_name)
                    source_blob.reload()
                    if str(source_blob.generation) != str(record.get("object_generation")):
                        raise BackupFailure("Primary backup generation differs from its VALID marker.")
                    encrypted_path = work / f"{backup_id}.rqb"
                    source_blob.download_to_filename(
                        str(encrypted_path),
                        if_generation_match=source_blob.generation,
                        checksum="crc32c",
                    )
                    digest = sha256_file(encrypted_path)
                    if digest != record.get("encrypted_sha256"):
                        raise BackupFailure("Primary encrypted backup failed SHA-256 verification.")

                    replica_blob = replica_bucket.blob(object_name)
                    try:
                        replica_blob.reload()
                        replica_path = work / f"{backup_id}.replica-existing.rqb"
                        replica_blob.download_to_filename(
                            str(replica_path),
                            if_generation_match=replica_blob.generation,
                            checksum="crc32c",
                        )
                        if sha256_file(replica_path) != digest:
                            raise BackupFailure("Existing replica object differs from the primary backup.")
                    except NotFound:
                        replica_blob.metadata = {
                            "backup_id": backup_id,
                            "source_project_ref": project_ref,
                            "encrypted_sha256": digest,
                            "replicated_from_bucket": source_name,
                            "replicated_from_generation": str(source_blob.generation),
                        }
                        replica_blob.upload_from_filename(
                            str(encrypted_path), if_generation_match=0, checksum="crc32c"
                        )
                        replica_blob.reload()
                        replica_path = work / f"{backup_id}.replica-readback.rqb"
                        replica_blob.download_to_filename(
                            str(replica_path),
                            if_generation_match=replica_blob.generation,
                            checksum="crc32c",
                        )
                        if sha256_file(replica_path) != digest:
                            raise BackupFailure("Replica read-back SHA-256 verification failed.")

                    replica_record = {
                        **record,
                        "object_generation": str(replica_blob.generation),
                        "replicated_from_bucket": source_name,
                        "replicated_from_generation": str(source_blob.generation),
                        "replicated_at": datetime.now(timezone.utc).isoformat(),
                    }
                    replica_marker = replica_bucket.blob(f"valid/{project_ref}/{backup_id}.json")
                    try:
                        replica_marker.reload()
                        existing = json.loads(replica_marker.download_as_bytes().decode("utf-8"))
                        if (existing.get("encrypted_sha256") != digest
                                or existing.get("source_project_ref") != project_ref
                                or existing.get("object_name") != object_name):
                            raise BackupFailure("Replica VALID marker conflicts with the source backup.")
                        if str(existing.get("object_generation")) != str(replica_blob.generation):
                            replica_marker.upload_from_string(
                                json.dumps(replica_record, sort_keys=True, separators=(",", ":")),
                                content_type="application/json",
                                if_generation_match=replica_marker.generation,
                            )
                    except NotFound:
                        replica_marker.upload_from_string(
                            json.dumps(replica_record, sort_keys=True, separators=(",", ":")),
                            content_type="application/json",
                            if_generation_match=0,
                        )
                    replicated += 1
                    LOG.info("Replicated verified backup_id=%s", backup_id)
                finally:
                    _release_lock(replica_lock_blob, replica_lock_generation)
                    _release_lock(lock_blob, lock_generation)
            except Exception:
                LOG.exception("Backup replication failed; source backup preserved.")
                raise
    LOG.info("Replication complete; replicated=%s skipped=%s", replicated, skipped)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        LOG.exception("Cloud backup replication failed.")
        raise
