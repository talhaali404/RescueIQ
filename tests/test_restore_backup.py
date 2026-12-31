import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from scripts.restore_backup import restore_sqlite_backup


def _backup_set(tmp_path: Path) -> Path:
    backup = tmp_path / "backup"
    backup.mkdir()
    entries = []
    for name in ("primary.sqlite3", "butterfly.sqlite3", "drone.sqlite3"):
        path = backup / name
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE restore_probe(value TEXT)")
            db.execute("INSERT INTO restore_probe VALUES (?)", (name,))
        entries.append({
            "backend": "sqlite",
            "file": name,
            "size_bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        })
    (backup / "manifest.json").write_text(
        json.dumps({"format_version": 1, "files": entries}), encoding="utf-8"
    )
    return backup


def test_restore_creates_isolated_copy_of_all_sqlite_databases(tmp_path):
    backup = _backup_set(tmp_path)
    destination = restore_sqlite_backup(backup, tmp_path / "restore-drill")
    assert sorted(path.name for path in destination.glob("*.sqlite3")) == [
        "butterfly.sqlite3", "drone.sqlite3", "primary.sqlite3"
    ]
    for path in destination.glob("*.sqlite3"):
        with sqlite3.connect(path) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert db.execute("SELECT COUNT(*) FROM restore_probe").fetchone()[0] == 1


def test_restore_refuses_to_overwrite_nonempty_destination(tmp_path):
    backup = _backup_set(tmp_path)
    destination = tmp_path / "restore-drill"
    destination.mkdir()
    sentinel = destination / "keep.txt"
    sentinel.write_text("do not overwrite", encoding="utf-8")
    with pytest.raises(FileExistsError):
        restore_sqlite_backup(backup, destination)
    assert sentinel.read_text(encoding="utf-8") == "do not overwrite"


def test_restore_fails_on_tampered_backup_before_writing(tmp_path):
    backup = _backup_set(tmp_path)
    with (backup / "primary.sqlite3").open("ab") as stream:
        stream.write(b"tamper")
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"][0]["size_bytes"] = (backup / "primary.sqlite3").stat().st_size
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    destination = tmp_path / "restore-drill"
    with pytest.raises(ValueError, match="Checksum mismatch"):
        restore_sqlite_backup(backup, destination)
    assert not destination.exists()
