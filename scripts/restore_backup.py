"""Restore a verified SQLite backup set into a new isolated directory.

This utility never overwrites existing files and intentionally does not alter
application environment variables or live database paths.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import tempfile
from pathlib import Path

from scripts.verify_backups import verify_backup
from scripts.backup_inventory import append_recovery_audit


def restore_sqlite_backup(backup_dir: Path, destination: Path) -> Path:
    backup_dir = backup_dir.expanduser().resolve()
    destination = destination.expanduser().resolve()
    verified = verify_backup(backup_dir)

    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    entries = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(entries, list) or len(entries) != len(verified):
        raise ValueError("This isolated restore utility accepts SQLite-only backup sets.")
    verified_names = set(verified)
    restore_names = set()
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("backend") != "sqlite":
            raise ValueError("This isolated restore utility accepts SQLite-only backup sets.")
        filename = entry.get("file")
        # Only copy filenames returned by the full verifier. The manifest is read
        # again here, so do not let a changed entry introduce a new filesystem path.
        if not isinstance(filename, str) or filename not in verified_names or filename in restore_names:
            raise ValueError("Backup manifest changed or contains an invalid restore entry.")
        restore_names.add(filename)
    if restore_names != verified_names:
        raise ValueError("Backup manifest changed during restore preparation.")
    if not entries:
        raise ValueError("No SQLite database files were found in this backup set.")
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise FileExistsError("Restore destination must not exist or must be an empty directory.")

    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".rescueiq-restore-", dir=destination.parent))
    destination_created = False
    try:
        # Stage and integrity-check every database before publishing any output.
        for entry in entries:
            source = backup_dir / entry["file"]
            target_name = entry["file"]
            staged_file = staging / target_name
            shutil.copy2(source, staged_file)
            # Revalidate the staged copy, not only the source checked earlier.
            # This detects source changes or copy corruption between verification
            # and staging before any restored files are published.
            if staged_file.stat().st_size != entry["size_bytes"]:
                raise RuntimeError(f"Staged SQLite backup size mismatch: {target_name}")
            digest = hashlib.sha256()
            with staged_file.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != entry["sha256"].lower():
                raise RuntimeError(f"Staged SQLite backup checksum mismatch: {target_name}")
            with sqlite3.connect(staged_file.resolve().as_uri() + "?mode=ro", uri=True) as db:
                integrity = db.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise RuntimeError(f"Restored SQLite database failed integrity check: {target_name}")

        if destination.exists():
            destination.rmdir()
        # Avoid Path.rename/os.rename: Windows security filters can deny directory
        # renames even when directory creation and file copies are permitted.
        destination.mkdir()
        destination_created = True
        for entry in entries:
            shutil.copy2(staging / entry["file"], destination / entry["file"])
        from datetime import datetime, timezone
        audit = {
            "event": "sqlite_backup_files_restored_to_isolated_directory",
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
            "source_backup_directory": backup_dir.name,
            "databases": [
                {
                    "database_id": entry.get("database_id", entry.get("source_name", entry["file"])),
                    "file": entry["file"],
                    "sha256": entry["sha256"],
                }
                for entry in entries
            ],
            "live_database_modified": False,
        }
        audit_path = destination / "restore_audit.json"
        with audit_path.open("x", encoding="utf-8") as stream:
            json.dump(audit, stream, indent=2, sort_keys=True)
            stream.write("\n")
        shutil.rmtree(staging, ignore_errors=True)
        return destination
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        if destination_created:
            shutil.rmtree(destination, ignore_errors=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Restore a SQLite backup to an isolated directory.")
    parser.add_argument("backup_dir", help="Timestamped backup directory")
    parser.add_argument("destination", help="New/empty isolated restore directory")
    args = parser.parse_args()
    from datetime import datetime, timezone
    import os
    import uuid
    operation_id = uuid.uuid4().hex
    started = datetime.now(timezone.utc).isoformat()
    append_recovery_audit({"event":"sqlite_restore_started","operation_id":operation_id,"backup_id":Path(args.backup_dir).name,"requested_database":"SQLite backup set","started_at_utc":started,"outcome":"STARTED","integrity_verification":"PENDING","decryption_outcome":"NOT_APPLICABLE","restoration_outcome":"PENDING","operator":os.environ.get("USERNAME") or os.environ.get("USER") or "operator"})
    try:
        restored = restore_sqlite_backup(Path(args.backup_dir), Path(args.destination))
        append_recovery_audit({"event":"sqlite_restore_completed","operation_id":operation_id,"backup_id":Path(args.backup_dir).name,"requested_database":"SQLite backup set","started_at_utc":started,"completed_at_utc":datetime.now(timezone.utc).isoformat(),"outcome":"SUCCESS","integrity_verification":"SUCCESS","decryption_outcome":"NOT_APPLICABLE","restoration_outcome":"SUCCESS","operator":os.environ.get("USERNAME") or os.environ.get("USER") or "operator"})
    except Exception as exc:
        append_recovery_audit({"event":"sqlite_restore_failed","operation_id":operation_id,"backup_id":Path(args.backup_dir).name,"requested_database":"SQLite backup set","started_at_utc":started,"failed_at_utc":datetime.now(timezone.utc).isoformat(),"outcome":"FAILED","failure_reason":f"{type(exc).__name__}: {exc}"[:500],"integrity_verification":"FAILED_OR_UNKNOWN","decryption_outcome":"NOT_APPLICABLE","restoration_outcome":"FAILED_OR_UNKNOWN","operator":os.environ.get("USERNAME") or os.environ.get("USER") or "operator"})
        raise
    print(f"Isolated restore completed: {restored}")
    print("Do not point production services at this directory without an approved recovery plan.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
