"""Verify a RescueIQ backup set without modifying live databases."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import sqlite3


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
    if not manifest_path.is_file():
        raise FileNotFoundError("Backup manifest is missing.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Backup manifest contains no database files.")

    verified = []
    for entry in entries:
        filename = entry.get("file")
        if not isinstance(filename, str) or Path(filename).name != filename:
            raise ValueError("Manifest contains an invalid backup filename.")
        path = backup_dir / filename
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError(f"Backup file is missing or is not a regular file: {filename}")
        digest = sha256_file(path)
        if digest != entry.get("sha256"):
            raise ValueError(f"Checksum mismatch: {filename}")

        backend = entry.get("backend")
        if backend == "sqlite":
            with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as db:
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
