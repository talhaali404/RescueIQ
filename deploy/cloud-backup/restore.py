"""Cloud Run Job: authenticate and restore one backup into an isolated target."""
from __future__ import annotations

import atexit
import hashlib
import json
import logging
import os
import subprocess
import tarfile
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import boto3
import psycopg
from botocore.config import Config
from botocore.exceptions import ClientError
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from google.cloud import kms, storage
from google.api_core.exceptions import PreconditionFailed

from main import BackupFailure, required, sha256_file, verify_artifact

LOG = logging.getLogger("rescueiq.cloud_restore")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")




def _acquire_restore_lock(bucket, source_ref: str, backup_id: str):
    lock = bucket.blob(f"operation-locks/{source_ref}/{backup_id}.json")
    payload = json.dumps({
        "operation": "restore",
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
                raise BackupFailure("This backup is currently being restored or retained.")
        except BackupFailure:
            raise
        except Exception as exc:
            raise BackupFailure("An existing backup operation lock is malformed.") from exc
        lock.delete(if_generation_match=lock.generation)
        lock.upload_from_string(payload, content_type="application/json", if_generation_match=0)
        lock.reload()
        return lock, lock.generation


def _release_restore_lock(lock, generation) -> None:
    try:
        lock.delete(if_generation_match=generation)
    except Exception:
        LOG.exception("Could not release restore operation lock; its lease will expire.")


def _target_empty(database_url: str) -> None:
    conninfo = conninfo_to_dict(database_url)
    if not conninfo.get("sslmode"):
        conninfo["sslmode"] = "require"
    conninfo.setdefault("connect_timeout", "10")
    with psycopg.connect(**conninfo) as connection:
        tables = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
        ).fetchall()
        routines = connection.execute(
            "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='public' AND p.prokind IN ('f','p')"
        ).fetchone()[0]
        public_relations = connection.execute(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','S','f')"
        ).fetchone()[0]
        custom_types = connection.execute(
            "SELECT count(*) FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace "
            "WHERE n.nspname='public' AND t.typtype IN ('c','d','e') "
            "AND t.typname NOT LIKE 'pg_%'"
        ).fetchone()[0]
        if tables or routines or custom_types or public_relations:
            raise BackupFailure(
                "Restore target is not empty; refusing to overwrite existing public objects."
            )


def _restore_args(database_url: str, dump_path: Path) -> tuple[list[str], dict[str, str]]:
    parsed = urlsplit(database_url)
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname:
        raise BackupFailure("Restore target must be a PostgreSQL connection URI.")
    username = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    database = unquote(parsed.path.lstrip("/"))
    if not username or not password or not database:
        raise BackupFailure("Restore target URI is missing username, password, or database.")
    query = dict((key, values[-1]) for key, values in parse_qs(parsed.query).items())
    sslmode = query.get("sslmode") or "require"
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        raise BackupFailure("Restore target connection must enforce TLS.")
    args = [
        "pg_restore", "--exit-on-error", "--no-owner", "--no-privileges",
        "--single-transaction", "--host", parsed.hostname,
        "--port", str(parsed.port or 5432), "--username", username,
        "--dbname", database, str(dump_path),
    ]
    env = os.environ.copy()
    env["PGPASSWORD"] = password
    env["PGSSLMODE"] = sslmode
    env["PGAPPNAME"] = "rescueiq-isolated-restore"
    return args, env


def _verify_counts(database_url: str, row_counts: dict[str, int]) -> None:
    conninfo = conninfo_to_dict(database_url)
    if not conninfo.get("sslmode"):
        conninfo["sslmode"] = "require"
    conninfo.setdefault("connect_timeout", "10")
    with psycopg.connect(**conninfo) as connection:
        for table_name, expected in row_counts.items():
            if not isinstance(table_name, str) or not isinstance(expected, int) or expected < 0:
                raise BackupFailure("Backup table-count manifest is invalid.")
            actual = connection.execute(
                sql.SQL("SELECT count(*) FROM public.{}").format(sql.Identifier(table_name))
            ).fetchone()[0]
            if int(actual) != expected:
                raise BackupFailure(f"Restored row count mismatch for public.{table_name}.")
        invalid_constraints = connection.execute(
            "SELECT count(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace "
            "WHERE n.nspname='public' AND NOT c.convalidated"
        ).fetchone()[0]
        if invalid_constraints:
            raise BackupFailure("Restore target contains unvalidated constraints.")




def _target_evidence_client():
    endpoint = required("RESCUEIQ_RESTORE_STORAGE_ENDPOINT_URL")
    region = required("RESCUEIQ_RESTORE_STORAGE_REGION")
    if not endpoint.startswith("https://"):
        raise BackupFailure("Restore evidence storage must use HTTPS.")
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=required("RESCUEIQ_RESTORE_STORAGE_ACCESS_KEY_ID"),
        aws_secret_access_key=required("RESCUEIQ_RESTORE_STORAGE_SECRET_ACCESS_KEY"),
        config=Config(connect_timeout=10, read_timeout=60,
                      retries={"max_attempts": 4, "mode": "standard"}),
    )


def _restore_evidence_objects(archive_path: Path, manifest: dict, target_bucket: str) -> int:
    client = _target_evidence_client()
    restored = 0
    with tarfile.open(name=str(archive_path), mode="r:gz") as archive:
        for entry in manifest.get("evidence", []):
            key = entry["key"]
            size = int(entry["size"])
            digest = entry["sha256"]
            content_type = entry.get("content_type") or "application/octet-stream"
            try:
                existing = client.get_object(Bucket=target_bucket, Key=key)
                if existing.get("ContentLength") != size:
                    raise BackupFailure("Target evidence object already exists with different size.")
                existing_digest = hashlib.sha256()
                existing_size = 0
                body = existing["Body"]
                try:
                    while chunk := body.read(1024 * 1024):
                        existing_size += len(chunk)
                        existing_digest.update(chunk)
                finally:
                    body.close()
                if existing_size == size and existing_digest.hexdigest() == digest:
                    restored += 1
                    continue
                raise BackupFailure("Target evidence object already exists with different content.")
            except ClientError as exc:
                code = str(exc.response.get("Error", {}).get("Code", ""))
                if code not in {"404", "NoSuchKey", "NotFound"}:
                    raise BackupFailure("Could not inspect target evidence storage.") from exc
            member = archive.extractfile(f"evidence/{key}")
            if member is None:
                raise BackupFailure("Verified archive is missing an evidence object.")
            client.put_object(
                Bucket=target_bucket,
                Key=key,
                Body=member,
                ContentLength=size,
                ContentType=content_type,
                CacheControl="private, no-store",
                Metadata={"sha256": digest},
            )
            uploaded = client.get_object(Bucket=target_bucket, Key=key)
            if uploaded.get("ContentLength") != size:
                raise BackupFailure("Restored evidence object failed destination size verification.")
            uploaded_digest = hashlib.sha256()
            uploaded_size = 0
            body = uploaded["Body"]
            try:
                while chunk := body.read(1024 * 1024):
                    uploaded_size += len(chunk)
                    uploaded_digest.update(chunk)
            finally:
                body.close()
            if uploaded_size != size or uploaded_digest.hexdigest() != digest:
                raise BackupFailure("Restored evidence object failed destination byte verification.")
            restored += 1
    return restored


def main() -> None:
    source_ref = required("RESCUEIQ_RESTORE_SOURCE_PROJECT_REF")
    target_ref = required("RESCUEIQ_RESTORE_TARGET_PROJECT_REF")
    if source_ref == target_ref:
        raise BackupFailure("Restore source and target project references must be different.")
    if required("RESCUEIQ_RESTORE_CONFIRMATION") != "RESTORE_TO_ISOLATED_NON_PRODUCTION":
        raise BackupFailure("Explicit isolated non-production restore confirmation is missing.")
    database_url = required("RESCUEIQ_RESTORE_DATABASE_URL")
    parsed = urlsplit(database_url)
    target_identity = (parsed.hostname or "") + " " + (parsed.username or "")
    if source_ref in target_identity:
        raise BackupFailure("Restore target connection appears to reference the source project.")
    if target_ref not in target_identity:
        raise BackupFailure("Restore target connection does not identify the declared non-production project.")
    bucket_name = required("RESCUEIQ_BACKUP_GCS_BUCKET")
    backup_id = required("RESCUEIQ_RESTORE_BACKUP_ID")
    gcs = storage.Client()
    bucket = gcs.bucket(bucket_name)
    operation_lock, operation_generation = _acquire_restore_lock(bucket, source_ref, backup_id)
    atexit.register(_release_restore_lock, operation_lock, operation_generation)
    marker_blob = bucket.blob(f"valid/{source_ref}/{backup_id}.json")
    if not marker_blob.exists():
        raise BackupFailure("Selected backup has no VALID verification marker.")
    marker = json.loads(marker_blob.download_as_bytes().decode("utf-8"))
    if marker.get("status") != "VALID" or marker.get("backup_id") != backup_id:
        raise BackupFailure("Selected backup verification marker is invalid.")
    object_name = marker.get("object_name")
    if not isinstance(object_name, str) or not object_name.startswith(f"rescueiq/{source_ref}/"):
        raise BackupFailure("Backup marker references an unexpected object.")
    blob = bucket.blob(object_name)
    blob.reload()
    if str(blob.generation) != str(marker.get("object_generation")):
        raise BackupFailure("Backup object generation does not match its VALID marker.")
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="rescueiq-isolated-restore-") as temp:
        work = Path(temp)
        encrypted = work / "selected-backup.rqb"
        blob.download_to_filename(str(encrypted), if_generation_match=blob.generation, checksum="crc32c")
        if marker.get("encrypted_sha256") != sha256_file(encrypted):
            raise BackupFailure("Selected encrypted backup failed SHA-256 verification.")
        manifest = verify_artifact(
            encrypted, kms.KeyManagementServiceClient(), source_ref, work
        )
        dump_path = work / f"{backup_id}.verified.dump"
        if not dump_path.is_file():
            raise BackupFailure("Authenticated PostgreSQL dump is missing.")
        _target_empty(database_url)
        evidence_bucket = required("RESCUEIQ_RESTORE_EVIDENCE_BUCKET")
        archive_path = work / f"{backup_id}.verified.tar.gz"
        evidence_restored = _restore_evidence_objects(archive_path, manifest, evidence_bucket)
        args, env = _restore_args(database_url, dump_path)
        result = subprocess.run(args, env=env, capture_output=True, text=True, timeout=7200)
        if result.returncode != 0:
            detail = (result.stderr or "pg_restore failed").strip()[-2000:]
            raise BackupFailure(f"Isolated database restore failed: {detail}")
        _verify_counts(database_url, manifest.get("database", {}).get("row_counts", {}))
        audit = {
            "status": "RESTORED_AND_VERIFIED",
            "backup_id": backup_id,
            "source_project_ref": source_ref,
            "target_project_ref": target_ref,
            "backup_object": object_name,
            "backup_generation": str(blob.generation),
            "verified_at": datetime.now(timezone.utc).isoformat(),
            "duration_seconds": round(time.monotonic() - started, 3),
            "database_tables_verified": len(manifest["database"]["row_counts"]),
            "database_schema": "public",
            "evidence_objects_verified": manifest["evidence_count"],
            "evidence_objects_restored": evidence_restored,
            "evidence_bytes_verified": manifest["evidence_total_bytes"],
        }
        audit_blob = bucket.blob(
            f"restore-audit/{source_ref}/{backup_id}/{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
        )
        audit_blob.upload_from_string(
            json.dumps(audit, sort_keys=True, separators=(",", ":")),
            content_type="application/json",
            if_generation_match=0,
        )
        LOG.info("Isolated restore verified backup_id=%s target=%s duration_seconds=%s",
                 backup_id, target_ref, audit["duration_seconds"])


if __name__ == "__main__":
    try:
        main()
    except Exception:
        LOG.exception("Isolated cloud restore failed.")
        raise
