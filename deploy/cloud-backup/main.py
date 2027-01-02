"""Cloud Run Job: export Supabase public data and private evidence to GCS.

The job is idempotent per execution, publishes a VALID marker only after a
read-back/decrypt/archive verification, and never uses a developer workstation.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import os
import secrets
import signal
import struct
import subprocess
import tarfile
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, unquote, urlsplit

import boto3
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from botocore.config import Config
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from google.cloud import kms, storage
from google.api_core.exceptions import NotFound, PreconditionFailed

LOG = logging.getLogger("rescueiq.cloud_backup")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")

MAGIC = b"RQB1"
FORMAT_VERSION = 1
CHUNK_SIZE = 1024 * 1024
MAX_EVIDENCE_BYTES = int(os.environ.get("RESCUEIQ_BACKUP_MAX_EVIDENCE_BYTES", str(2 * 1024**3)))
LOCK_LEASE_SECONDS = int(os.environ.get("RESCUEIQ_BACKUP_LOCK_LEASE_SECONDS", "10800"))
if MAX_EVIDENCE_BYTES <= 0 or LOCK_LEASE_SECONDS < 3600:
    raise RuntimeError("Cloud backup capacity or lock lease configuration is invalid.")


class BackupFailure(RuntimeError):
    """A backup attempt that must not be published as valid."""


def required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise BackupFailure(f"Required cloud backup setting is missing: {name}")
    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def parse_database_url(value: str) -> tuple[list[str], dict[str, str]]:
    parsed = urlsplit(value)
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname:
        raise BackupFailure("Backup database URL must be a PostgreSQL connection URI.")
    username = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    database = unquote(parsed.path.lstrip("/"))
    if not username or not password or not database:
        raise BackupFailure("Backup database URI is missing username, password, or database name.")
    port = str(parsed.port or 5432)
    query = parse_qs(parsed.query, keep_blank_values=True)
    sslmode = query.get("sslmode", ["require"])[0] or "require"
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        raise BackupFailure("Backup database connection must enforce TLS.")
    args = [
        "pg_dump", "--format=custom", "--no-owner", "--no-privileges",
        "--schema=public", "--host", parsed.hostname, "--port", port,
        "--username", username, "--dbname", database,
    ]
    env = os.environ.copy()
    env["PGPASSWORD"] = password
    env["PGSSLMODE"] = sslmode
    env["PGAPPNAME"] = "rescueiq-cloud-backup"
    return args, env


def run_pg_dump(destination: Path) -> dict[str, int]:
    database_url = required("RESCUEIQ_BACKUP_DATABASE_URL")
    conninfo = conninfo_to_dict(database_url)
    if not conninfo.get("sslmode"):
        conninfo["sslmode"] = "require"
    if not conninfo.get("connect_timeout"):
        conninfo["connect_timeout"] = "10"
    args, env = parse_database_url(database_url)
    LOG.info("Starting PostgreSQL public-schema export with a shared snapshot.")
    # Export row counts and pg_dump from one REPEATABLE READ snapshot so the
    # recovery drill can compare exact table counts without race conditions.
    with psycopg.connect(**conninfo) as connection:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        snapshot = connection.execute("SELECT pg_export_snapshot()").fetchone()[0]
        table_names = [
            row[0] for row in connection.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
            ).fetchall()
        ]
        row_counts: dict[str, int] = {}
        for table_name in table_names:
            count = connection.execute(
                sql.SQL("SELECT count(*) FROM public.{}").format(sql.Identifier(table_name))
            ).fetchone()[0]
            row_counts[table_name] = int(count)
        args.extend(["--snapshot", snapshot, "--file", str(destination)])
        result = subprocess.run(args, env=env, capture_output=True, text=True, timeout=7200)
        if result.returncode != 0:
            detail = (result.stderr or "pg_dump failed").strip()[-2000:]
            raise BackupFailure(f"PostgreSQL export failed: {detail}")
    if not destination.is_file() or destination.stat().st_size == 0:
        raise BackupFailure("PostgreSQL export produced an empty archive.")
    check = subprocess.run(
        ["pg_restore", "--list", str(destination)],
        env=env, capture_output=True, text=True, timeout=300,
    )
    if check.returncode != 0:
        raise BackupFailure("PostgreSQL archive validation failed.")
    LOG.info("PostgreSQL archive created; tables=%s bytes=%s", len(row_counts), destination.stat().st_size)
    return row_counts


def s3_client():
    endpoint = required("RESCUEIQ_BACKUP_STORAGE_ENDPOINT_URL")
    region = required("RESCUEIQ_BACKUP_STORAGE_REGION")
    access_key = required("RESCUEIQ_BACKUP_STORAGE_ACCESS_KEY_ID")
    secret_key = required("RESCUEIQ_BACKUP_STORAGE_SECRET_ACCESS_KEY")
    if not endpoint.startswith("https://"):
        raise BackupFailure("Evidence source storage must use HTTPS.")
    return boto3.client(
        "s3", endpoint_url=endpoint, region_name=region,
        aws_access_key_id=access_key, aws_secret_access_key=secret_key,
        config=Config(connect_timeout=10, read_timeout=60,
                      retries={"max_attempts": 4, "mode": "standard"}),
    )


def safe_evidence_path(root: Path, key: str) -> Path:
    relative = PurePosixPath(key)
    if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise BackupFailure("Evidence object key contains an unsafe path.")
    target = root.joinpath(*relative.parts).resolve()
    if root.resolve() not in target.parents:
        raise BackupFailure("Evidence object resolved outside the backup directory.")
    return target


def copy_evidence(destination: Path) -> list[dict[str, object]]:
    bucket = required("RESCUEIQ_BACKUP_EVIDENCE_BUCKET")
    prefix = os.environ.get(
        "RESCUEIQ_BACKUP_EVIDENCE_PREFIX", "private/organization-evidence/"
    ).strip()
    if not prefix.endswith("/"):
        prefix += "/"
    client = s3_client()
    paginator = client.get_paginator("list_objects_v2")
    entries: list[dict[str, object]] = []
    total = 0
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for item in page.get("Contents", []):
            key = item.get("Key")
            size = int(item.get("Size", -1))
            if not isinstance(key, str) or not key or size < 0:
                raise BackupFailure("Evidence storage returned invalid object metadata.")
            total += size
            if total > MAX_EVIDENCE_BYTES:
                raise BackupFailure("Evidence export exceeds configured cloud backup capacity.")
            target = safe_evidence_path(destination, key)
            target.parent.mkdir(parents=True, exist_ok=True)
            response = client.get_object(Bucket=bucket, Key=key)
            digest = hashlib.sha256()
            written = 0
            with target.open("wb") as output:
                body = response["Body"]
                while chunk := body.read(CHUNK_SIZE):
                    written += len(chunk)
                    if written > size or written > MAX_EVIDENCE_BYTES:
                        raise BackupFailure("Evidence object size changed during export.")
                    digest.update(chunk)
                    output.write(chunk)
            if written != size:
                raise BackupFailure("Evidence object was truncated during export.")
            expected = (response.get("Metadata") or {}).get("sha256")
            actual = digest.hexdigest()
            if expected and not secrets.compare_digest(expected.lower(), actual):
                raise BackupFailure("Evidence object SHA-256 does not match stored metadata.")
            entries.append({"key": key, "size": written, "sha256": actual, "content_type": response.get("ContentType", "application/octet-stream")})
    LOG.info("Evidence export completed; objects=%s bytes=%s", len(entries), total)
    return entries


def build_archive(work: Path, evidence_entries: list[dict[str, object]],
                  backup_id: str, created_at: str, project_ref: str) -> tuple[Path, dict[str, object]]:
    dump_path = work / "database.dump"
    evidence_path = work / "evidence"
    evidence_path.mkdir(exist_ok=True)
    row_counts = run_pg_dump(dump_path)
    manifest = {
        "format_version": FORMAT_VERSION,
        "backup_id": backup_id,
        "source_project_ref": project_ref,
        "created_at": created_at,
        "database": {
            "format": "postgresql-custom",
            "schemas": ["public"],
            "file": "database.dump",
            "size": dump_path.stat().st_size,
            "sha256": sha256_file(dump_path),
            "row_counts": row_counts,
        },
        "evidence": evidence_entries,
        "evidence_count": len(evidence_entries),
        "evidence_total_bytes": sum(int(item["size"]) for item in evidence_entries),
    }
    manifest_path = work / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    archive_path = work / "rescueiq-backup.tar.gz"
    with tarfile.open(archive_path, "w:gz") as archive:
        archive.add(dump_path, arcname="database.dump")
        archive.add(manifest_path, arcname="manifest.json")
        archive.add(evidence_path, arcname="evidence")
    return archive_path, manifest


def encrypt_archive(archive_path: Path, backup_id: str, created_at: str,
                    project_ref: str) -> tuple[Path, dict[str, object]]:
    kms_key_name = required("RESCUEIQ_BACKUP_KMS_KEY_NAME")
    client = kms.KeyManagementServiceClient()
    dek = secrets.token_bytes(32)
    nonce = secrets.token_bytes(12)
    aad_fields = {
        "format": "RescueIQ-Backup",
        "format_version": FORMAT_VERSION,
        "backup_id": backup_id,
        "source_project_ref": project_ref,
        "created_at": created_at,
        "kms_key_name": kms_key_name,
    }
    aad = json.dumps(aad_fields, sort_keys=True, separators=(",", ":")).encode("utf-8")
    wrapped = client.encrypt(request={
        "name": kms_key_name,
        "plaintext": dek,
        "additional_authenticated_data": aad,
    })
    encryptor = Cipher(algorithms.AES(dek), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(aad)
    cipher_path = archive_path.parent / f"{backup_id}.ciphertext"
    plaintext_digest = hashlib.sha256()
    ciphertext_digest = hashlib.sha256()
    with archive_path.open("rb") as source, cipher_path.open("wb") as encrypted:
        while chunk := source.read(CHUNK_SIZE):
            plaintext_digest.update(chunk)
            encrypted_chunk = encryptor.update(chunk)
            ciphertext_digest.update(encrypted_chunk)
            encrypted.write(encrypted_chunk)
        final_chunk = encryptor.finalize()
        ciphertext_digest.update(final_chunk)
        encrypted.write(final_chunk)
    header = {
        **aad_fields,
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "tag": base64.b64encode(encryptor.tag).decode("ascii"),
        "wrapped_dek": base64.b64encode(wrapped.ciphertext).decode("ascii"),
        "kms_key_version": getattr(wrapped, "name", kms_key_name),
        "aad": base64.b64encode(aad).decode("ascii"),
        "plaintext_sha256": plaintext_digest.hexdigest(),
        "ciphertext_sha256": ciphertext_digest.hexdigest(),
    }
    header_bytes = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")
    artifact_path = archive_path.parent / f"{backup_id}.rqb"
    with artifact_path.open("wb") as output, cipher_path.open("rb") as encrypted:
        output.write(MAGIC)
        output.write(struct.pack(">I", len(header_bytes)))
        output.write(header_bytes)
        while chunk := encrypted.read(CHUNK_SIZE):
            output.write(chunk)
    cipher_path.unlink(missing_ok=True)
    metadata = {
        "encrypted_sha256": sha256_file(artifact_path),
        "plaintext_sha256": header["plaintext_sha256"],
        "kms_key_version": header["kms_key_version"],
        "kms_key_name": kms_key_name,
    }
    return artifact_path, metadata

def verify_artifact(path: Path, kms_client, expected_project_ref: str,
                    work_dir: Path) -> dict[str, object]:
    with path.open("rb") as source:
        prefix = source.read(8)
        if len(prefix) < 8 or prefix[:4] != MAGIC:
            raise BackupFailure("Encrypted backup envelope header is invalid.")
        header_size = struct.unpack(">I", prefix[4:8])[0]
        if header_size <= 0 or header_size > 65536:
            raise BackupFailure("Encrypted backup envelope length is invalid.")
        header_bytes = source.read(header_size)
        if len(header_bytes) != header_size:
            raise BackupFailure("Encrypted backup envelope header is truncated.")
        header = json.loads(header_bytes.decode("utf-8"))
        if header.get("format") != "RescueIQ-Backup" or header.get("format_version") != FORMAT_VERSION:
            raise BackupFailure("Encrypted backup format version is unsupported.")
        if header.get("source_project_ref") != expected_project_ref:
            raise BackupFailure("Backup source project identity does not match.")
        aad_fields = {
            "format": header["format"],
            "format_version": header["format_version"],
            "backup_id": header["backup_id"],
            "source_project_ref": header["source_project_ref"],
            "created_at": header["created_at"],
            "kms_key_name": header["kms_key_name"],
        }
        expected_aad = json.dumps(aad_fields, sort_keys=True, separators=(",", ":")).encode("utf-8")
        aad = base64.b64decode(header["aad"], validate=True)
        if not secrets.compare_digest(aad, expected_aad):
            raise BackupFailure("Authenticated backup metadata does not match its envelope.")
        wrapped_dek = base64.b64decode(header["wrapped_dek"], validate=True)
        nonce = base64.b64decode(header["nonce"], validate=True)
        tag = base64.b64decode(header["tag"], validate=True)
        if len(nonce) != 12 or len(tag) != 16:
            raise BackupFailure("AES-GCM nonce or authentication tag has an invalid length.")
        decrypted = kms_client.decrypt(request={
            "name": header["kms_key_name"],
            "ciphertext": wrapped_dek,
            "additional_authenticated_data": aad,
        })
        decryptor = Cipher(
            algorithms.AES(decrypted.plaintext), modes.GCM(nonce, tag)
        ).decryptor()
        decryptor.authenticate_additional_data(aad)
        ciphertext_digest = hashlib.sha256()
        plaintext_digest = hashlib.sha256()
        plaintext_path = work_dir / f"{header['backup_id']}.verified.tar.gz"
        with plaintext_path.open("wb") as output:
            while chunk := source.read(CHUNK_SIZE):
                ciphertext_digest.update(chunk)
                plain_chunk = decryptor.update(chunk)
                plaintext_digest.update(plain_chunk)
                output.write(plain_chunk)
            try:
                final_chunk = decryptor.finalize()
            except InvalidTag as exc:
                plaintext_path.unlink(missing_ok=True)
                raise BackupFailure("Backup AES-256-GCM authentication failed.") from exc
            plaintext_digest.update(final_chunk)
            output.write(final_chunk)
        if not secrets.compare_digest(ciphertext_digest.hexdigest(), header["ciphertext_sha256"]):
            plaintext_path.unlink(missing_ok=True)
            raise BackupFailure("Encrypted backup ciphertext digest mismatch.")
        if not secrets.compare_digest(plaintext_digest.hexdigest(), header["plaintext_sha256"]):
            plaintext_path.unlink(missing_ok=True)
            raise BackupFailure("Authenticated backup plaintext digest mismatch.")
    with tarfile.open(name=str(plaintext_path), mode="r:gz") as archive:
        names = {member.name for member in archive.getmembers()}
        if "database.dump" not in names or "manifest.json" not in names:
            raise BackupFailure("Backup archive is missing required database or manifest files.")
        manifest_file = archive.extractfile("manifest.json")
        if manifest_file is None:
            raise BackupFailure("Backup manifest could not be read.")
        manifest = json.loads(manifest_file.read().decode("utf-8"))
        if manifest.get("source_project_ref") != expected_project_ref:
            raise BackupFailure("Encrypted manifest project identity mismatch.")
        dump_file = archive.extractfile("database.dump")
        if dump_file is None:
            raise BackupFailure("Database dump could not be read.")
        dump_path = work_dir / f"{header['backup_id']}.verified.dump"
        dump_digest = hashlib.sha256()
        dump_size = 0
        with dump_path.open("wb") as dump:
            while chunk := dump_file.read(CHUNK_SIZE):
                dump_size += len(chunk)
                dump_digest.update(chunk)
                dump.write(chunk)
        database_manifest = manifest.get("database", {})
        if dump_size != database_manifest.get("size") or not secrets.compare_digest(
            dump_digest.hexdigest(), database_manifest.get("sha256", "")
        ):
            raise BackupFailure("Database dump does not match the encrypted manifest.")
        if not isinstance(database_manifest.get("row_counts"), dict):
            raise BackupFailure("Database table-count inventory is missing.")
        evidence_entries = manifest.get("evidence")
        if not isinstance(evidence_entries, list) or manifest.get("evidence_count") != len(evidence_entries):
            raise BackupFailure("Evidence inventory is missing or inconsistent.")
        if len({entry.get("key") for entry in evidence_entries if isinstance(entry, dict)}) != len(evidence_entries):
            raise BackupFailure("Evidence inventory contains duplicate object keys.")
        evidence_total = 0
        for entry in evidence_entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("key"), str):
                raise BackupFailure("Evidence manifest entry is malformed.")
            key = entry["key"]
            relative = PurePosixPath(key)
            if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
                raise BackupFailure("Evidence manifest contains an unsafe object key.")
            member = archive.extractfile(f"evidence/{key}")
            if member is None:
                raise BackupFailure("Evidence object is missing from the encrypted archive.")
            digest = hashlib.sha256()
            size = 0
            while chunk := member.read(CHUNK_SIZE):
                size += len(chunk)
                digest.update(chunk)
            if size != entry.get("size") or not secrets.compare_digest(digest.hexdigest(), entry.get("sha256", "")):
                raise BackupFailure("Evidence object failed encrypted archive integrity verification.")
            evidence_total += size
        if evidence_total != manifest.get("evidence_total_bytes"):
            raise BackupFailure("Evidence archive total size does not match its manifest.")
        check = subprocess.run(
            ["pg_restore", "--list", str(dump_path)],
            capture_output=True, text=True, timeout=300,
        )
        if check.returncode != 0:
            raise BackupFailure("Read-back PostgreSQL archive validation failed.")
    return manifest

def acquire_lock(bucket, project_ref: str, backup_id: str):
    lock = bucket.blob(f"locks/{project_ref}/daily.json")
    payload = json.dumps({
        "backup_id": backup_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "lease_expires_at": (datetime.now(timezone.utc) + timedelta(seconds=LOCK_LEASE_SECONDS)).isoformat(),
    }).encode("utf-8")
    try:
        lock.upload_from_string(payload, content_type="application/json", if_generation_match=0)
        lock.reload()
        return lock, lock.generation
    except PreconditionFailed:
        lock.reload()
        try:
            current = json.loads(lock.download_as_bytes().decode("utf-8"))
            expiry = datetime.fromisoformat(current["lease_expires_at"])
        except Exception as exc:
            raise BackupFailure("An existing backup lock is malformed; manual review is required.") from exc
        if expiry.tzinfo is None or expiry > datetime.now(timezone.utc):
            raise BackupFailure("A cloud backup job already holds the daily execution lease.")
        lock.delete(if_generation_match=lock.generation)
        lock.upload_from_string(payload, content_type="application/json", if_generation_match=0)
        lock.reload()
        return lock, lock.generation


def run_backup() -> None:
    project_ref = required("RESCUEIQ_BACKUP_SOURCE_PROJECT_REF")
    destination_bucket = required("RESCUEIQ_BACKUP_GCS_BUCKET")
    kms_key_name = required("RESCUEIQ_BACKUP_KMS_KEY_NAME")
    backup_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    gcs = storage.Client()
    bucket = gcs.bucket(destination_bucket)
    lock, lock_generation = acquire_lock(bucket, project_ref, backup_id)
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="rescueiq-cloud-backup-") as temp:
            work = Path(temp)
            evidence_entries = copy_evidence(work / "evidence")
            archive_path, manifest = build_archive(work, evidence_entries, backup_id, created_at, project_ref)
            artifact_path, crypto_metadata = encrypt_archive(archive_path, backup_id, created_at, project_ref)
            object_name = f"rescueiq/{project_ref}/{created_at[:10]}/{backup_id}.rqb"
            blob = bucket.blob(object_name)
            blob.metadata = {
                "backup_id": backup_id,
                "source_project_ref": project_ref,
                "encrypted_sha256": crypto_metadata["encrypted_sha256"],
                "kms_key_version": str(crypto_metadata["kms_key_version"]),
                "state": "UPLOADED_UNVERIFIED",
            }
            blob.upload_from_filename(str(artifact_path), if_generation_match=0, checksum="crc32c")
            blob.reload()
            with tempfile.NamedTemporaryFile(prefix="rescueiq-cloud-readback-", suffix=".rqb") as readback:
                blob.download_to_filename(readback.name, if_generation_match=blob.generation, checksum="crc32c")
                if not secrets.compare_digest(sha256_file(Path(readback.name)), crypto_metadata["encrypted_sha256"]):
                    raise BackupFailure("Cloud backup read-back SHA-256 verification failed.")
                verified_manifest = verify_artifact(Path(readback.name), kms.KeyManagementServiceClient(), project_ref, work)
            if verified_manifest.get("backup_id") != backup_id:
                raise BackupFailure("Read-back manifest backup ID mismatch.")
            valid_record = {
                "status": "VALID",
                "backup_id": backup_id,
                "source_project_ref": project_ref,
                "object_name": object_name,
                "object_generation": str(blob.generation),
                "encrypted_sha256": crypto_metadata["encrypted_sha256"],
                "plaintext_sha256": crypto_metadata["plaintext_sha256"],
                "kms_key_name": kms_key_name,
                "kms_key_version": crypto_metadata["kms_key_version"],
                "verified_at": datetime.now(timezone.utc).isoformat(),
                "database_schema": "public",
                "evidence_count": manifest["evidence_count"],
                "evidence_total_bytes": manifest["evidence_total_bytes"],
            }
            marker = bucket.blob(f"valid/{project_ref}/{backup_id}.json")
            marker.upload_from_string(
                json.dumps(valid_record, sort_keys=True, separators=(",", ":")),
                content_type="application/json",
                if_generation_match=0,
            )
            LOG.info("Backup VALID id=%s object=%s duration_seconds=%.1f",
                     backup_id, object_name, time.monotonic() - started)
    finally:
        try:
            lock.delete(if_generation_match=lock_generation)
        except NotFound:
            pass


def _handle_termination(signum, _frame):
    raise BackupFailure(f"Backup interrupted by signal {signum}.")


def main() -> None:
    signal.signal(signal.SIGTERM, _handle_termination)
    signal.signal(signal.SIGINT, _handle_termination)
    run_backup()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        LOG.exception("Cloud backup failed; no VALID marker should be published.")
        raise
