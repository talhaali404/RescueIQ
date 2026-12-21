import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from scripts.backup_databases import create_backup


def _make_db(path: Path, value: str):
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE sample(value TEXT NOT NULL)")
        db.execute("INSERT INTO sample(value) VALUES (?)", (value,))


def test_backup_copies_all_three_sqlite_databases_and_writes_checksums(tmp_path, monkeypatch):
    sources = {
        "RESCUEIQ_DB_PATH": tmp_path / "source-primary.db",
        "RESCUEIQ_BUTTERFLY_DB_PATH": tmp_path / "source-butterfly.db",
        "RESCUEIQ_DRONE_DB_PATH": tmp_path / "source-drone.db",
    }
    for key, path in sources.items():
        _make_db(path, key)
        monkeypatch.setenv(key, str(path))
    monkeypatch.delenv("RESCUEIQ_DATABASE_URL", raising=False)

    backup_dir = create_backup(tmp_path / "backups")
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))

    assert len(manifest["files"]) == 3
    for entry in manifest["files"]:
        copied = backup_dir / entry["file"]
        assert copied.is_file()
        assert entry["integrity_check"] == "ok"
        assert hashlib.sha256(copied.read_bytes()).hexdigest() == entry["sha256"]
        with sqlite3.connect(copied) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert db.execute("SELECT COUNT(*) FROM sample").fetchone()[0] == 1


def test_backup_fails_closed_when_required_sqlite_database_is_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("RESCUEIQ_DB_PATH", str(tmp_path / "missing-primary.db"))
    monkeypatch.setenv("RESCUEIQ_BUTTERFLY_DB_PATH", str(tmp_path / "missing-butterfly.db"))
    monkeypatch.setenv("RESCUEIQ_DRONE_DB_PATH", str(tmp_path / "missing-drone.db"))
    monkeypatch.delenv("RESCUEIQ_DATABASE_URL", raising=False)

    with pytest.raises(FileNotFoundError):
        create_backup(tmp_path / "backups")

    assert list((tmp_path / "backups").iterdir()) == []
