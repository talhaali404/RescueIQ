import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from scripts.verify_backups import verify_backup


def _backup_set(tmp_path: Path) -> Path:
    backup = tmp_path / "backup"
    backup.mkdir()
    database = backup / "primary.sqlite3"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE incidents(id INTEGER PRIMARY KEY)")
        db.execute("INSERT INTO incidents DEFAULT VALUES")
    manifest = {
        "format_version": 1,
        "files": [{
            "backend": "sqlite",
            "file": database.name,
            "size_bytes": database.stat().st_size,
            "sha256": hashlib.sha256(database.read_bytes()).hexdigest(),
        }],
    }
    (backup / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return backup


def test_verify_backup_checks_checksum_and_sqlite_integrity(tmp_path):
    backup = _backup_set(tmp_path)
    assert verify_backup(backup) == ["primary.sqlite3"]


def test_verify_backup_rejects_checksum_mismatch(tmp_path):
    backup = _backup_set(tmp_path)
    database = backup / "primary.sqlite3"
    database.write_bytes(database.read_bytes() + b"tampered")
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"][0]["size_bytes"] = database.stat().st_size
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        verify_backup(backup)


def test_verify_backup_rejects_path_traversal_in_manifest(tmp_path):
    backup = _backup_set(tmp_path)
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"][0]["file"] = "../outside.db"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid or duplicate backup filename"):
        verify_backup(backup)
