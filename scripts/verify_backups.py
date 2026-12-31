"""Verify a RescueIQ backup set without modifying live databases."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import sqlite3


MAX_MANIFEST_BYTES = 1024 * 1024
MAX_BACKUP_FILES = 16


def sha256_file(path: Path) -> str:
    """Hash large backup archives incrementally without loading them into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_backup(backup_dir: Path) -> list[str]:
    backup_dir = backup_dir.expanduser().resolve()
    manifest_path = backup_dir / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise FileNotFoundError("Backup manifest is missing or is not a regular file.")
    if manifest_path.stat().st_size > MAX_MANIFEST_BYTES:
        raise ValueError("Backup manifest exceeds the supported size limit.")
    with manifest_path.open("rb") as stream:
        raw_manifest = stream.read(MAX_MANIFEST_BYTES + 1)
    if len(raw_manifest) > MAX_MANIFEST_BYTES:
        raise ValueError("Backup manifest exceeds the supported size limit.")
    manifest = json.loads(raw_manifest)
    version = manifest.get("format_version") if isinstance(manifest, dict) else None
    if isinstance(version, bool) or not isinstance(version, int) or version not in {1, 2}:
        raise ValueError("Backup manifest format is invalid or unsupported.")
    if version == 2:
        if manifest.get("format") != "RescueIQ database backup set":
            raise ValueError("Backup manifest identity is invalid.")
        created_at = manifest.get("created_at_utc")
        if not isinstance(created_at, str):
            raise ValueError("Backup manifest creation timestamp is missing.")
        try:
            from datetime import datetime
            parsed_created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("Backup manifest creation timestamp is invalid.") from exc
        if parsed_created.tzinfo is None:
            raise ValueError("Backup manifest creation timestamp must include a timezone.")
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Backup manifest contains no database files.")
    if len(entries) > MAX_BACKUP_FILES:
        raise ValueError("Backup manifest contains more files than the supported limit.")

    verified = []
    seen_filenames = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Backup manifest contains an invalid file entry.")
        filename = entry.get("file")
        if (not isinstance(filename, str) or not filename or len(filename) > 255
                or filename.lower() == "manifest.json" or not filename[0].isascii()
                or not filename[0].isalnum()
                or any(not char.isascii() or not (char.isalnum() or char in "._-")
                       for char in filename)
                or Path(filename).name != filename or filename in {".", ".."}
                or filename in seen_filenames):
            raise ValueError("Manifest contains an invalid or duplicate backup filename.")
        seen_filenames.add(filename)
        if version == 2:
            database_id = entry.get("database_id")
            coverage = entry.get("coverage")
            started = entry.get("snapshot_started_at_utc")
            completed = entry.get("snapshot_completed_at_utc")
            if not isinstance(database_id, str) or not database_id or coverage not in {
                "schema_and_data", "full_database_schema_and_data"
            }:
                raise ValueError(f"Backup database metadata is invalid: {filename}")
            try:
                from datetime import datetime
                start_time = datetime.fromisoformat(started.replace("Z", "+00:00"))
                end_time = datetime.fromisoformat(completed.replace("Z", "+00:00"))
            except (AttributeError, ValueError) as exc:
                raise ValueError(f"Backup snapshot timestamps are invalid: {filename}") from exc
            if start_time.tzinfo is None or end_time.tzinfo is None or end_time < start_time:
                raise ValueError(f"Backup snapshot time range is invalid: {filename}")
        backend = entry.get("backend")
        if backend not in {"sqlite", "postgresql"}:
            raise ValueError(f"Unsupported backup backend for {filename}.")
        path = backup_dir / filename
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError(f"Backup file is missing or is not a regular file: {filename}")
        expected_size = entry.get("size_bytes")
        if (not isinstance(expected_size, int) or isinstance(expected_size, bool)
                or expected_size < 0 or path.stat().st_size != expected_size):
            raise ValueError(f"Backup size mismatch: {filename}")
        expected_digest = entry.get("sha256")
        if (not isinstance(expected_digest, str) or len(expected_digest) != 64
                or any(char not in "0123456789abcdef" for char in expected_digest.lower())):
            raise ValueError(f"Manifest contains an invalid SHA-256 digest: {filename}")
        digest = sha256_file(path)
        if digest != expected_digest.lower():
            raise ValueError(f"Checksum mismatch: {filename}")

        if backend == "sqlite":
            with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
                result = db.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0] != "ok":
                raise ValueError(f"SQLite integrity check failed: {filename}")
        elif backend == "postgresql":
            pg_restore = shutil.which("pg_restore")
            if not pg_restore:
                raise RuntimeError("PostgreSQL verification requires pg_restore on PATH.")
            result = subprocess.run(
                [pg_restore, "--list", str(path)], capture_output=True,
                text=True, timeout=120,
            )
            if result.returncode or not result.stdout.strip():
                raise ValueError(f"PostgreSQL archive validation failed: {filename}")
        else:
            raise ValueError(f"Unsupported backup backend for {filename}.")
        verified.append(filename)
    if version == 2:
        identities = {entry.get("database_id") for entry in entries if isinstance(entry, dict)}
        if manifest.get("primary_backend") == "postgresql":
            if identities != {"rescueiq-postgresql"} or len(entries) != 1:
                raise ValueError("PostgreSQL backup must contain the single shared RescueIQ database.")
            if entries[0].get("coverage") != "full_database_schema_and_data":
                raise ValueError("PostgreSQL backup does not declare full schema/data coverage.")
        elif manifest.get("primary_backend") == "sqlite":
            if identities != {"core", "butterfly", "drone"} or len(entries) != 3:
                raise ValueError("SQLite backup must contain core, Butterfly and Drone databases.")
        else:
            raise ValueError("Backup manifest primary backend is unsupported.")
    return verified


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a RescueIQ database backup set.")
    parser.add_argument("backup_dir", help="Path to one timestamped backup directory")
    args = parser.parse_args()
    files = verify_backup(Path(args.backup_dir))
    print(f"Verified {len(files)} database backup(s):")
    for filename in files:
        print(f" - {filename}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
