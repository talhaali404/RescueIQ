"""End-to-end test for the complete SQLite backup, verify and restore path."""
import sqlite3
from pathlib import Path

from scripts.backup_databases import create_backup
from scripts.restore_backup import restore_sqlite_backup
from scripts.verify_backups import verify_backup


def _make_database(path: Path, marker: str) -> None:
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE restore_probe (value TEXT NOT NULL)")
        db.execute("INSERT INTO restore_probe(value) VALUES (?)", (marker,))


def test_complete_three_database_backup_verify_restore_drill(tmp_path, monkeypatch):
    sources = {
        "RESCUEIQ_DB_PATH": (tmp_path / "source-primary.db", "primary-data"),
        "RESCUEIQ_BUTTERFLY_DB_PATH": (tmp_path / "source-butterfly.db", "butterfly-data"),
        "RESCUEIQ_DRONE_DB_PATH": (tmp_path / "source-drone.db", "drone-data"),
    }
    for env_name, (path, marker) in sources.items():
        _make_database(path, marker)
        monkeypatch.setenv(env_name, str(path))
    monkeypatch.delenv("RESCUEIQ_DATABASE_URL", raising=False)

    # Exercise the actual backup utility, manifest verifier and isolated restore
    # utility as one continuous operation using disposable test databases.
    backup_dir = create_backup(tmp_path / "backups")
    verified_files = verify_backup(backup_dir)
    assert verified_files == [
        "primary.sqlite3",
        "butterfly.sqlite3",
        "drone.sqlite3",
    ]

    restored_dir = restore_sqlite_backup(backup_dir, tmp_path / "restore-drill")
    expected = {
        "primary.sqlite3": "primary-data",
        "butterfly.sqlite3": "butterfly-data",
        "drone.sqlite3": "drone-data",
    }
    for filename, marker in expected.items():
        restored_path = restored_dir / filename
        assert restored_path.is_file()
        with sqlite3.connect(restored_path) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert db.execute(
                "SELECT value FROM restore_probe"
            ).fetchone()[0] == marker
