import os
import sqlite3

import pytest

psycopg = pytest.importorskip("psycopg")
from scripts.migrate_sqlite_to_postgres import migrate


TABLES = (
    "audit_events",
    "escalation_history",
    "app_settings",
    "incidents",
    "response_teams",
    "users",
    "notifications",
    "password_reset_tokens",
)


@pytest.fixture
def postgres_dsn():
    dsn = os.environ.get("RESCUEIQ_POSTGRES_TEST_DSN")
    if not dsn:
        pytest.skip("Set RESCUEIQ_POSTGRES_TEST_DSN to a disposable PostgreSQL database.")

    # This fixture is intended only for the disposable CI PostgreSQL service.
    with psycopg.connect(dsn) as db:
        for table in TABLES:
            db.execute(f'DROP TABLE IF EXISTS "{table}" CASCADE')
        db.execute("DROP TABLE IF EXISTS schema_migrations CASCADE")

    yield dsn

    with psycopg.connect(dsn) as db:
        for table in TABLES:
            db.execute(f'DROP TABLE IF EXISTS "{table}" CASCADE')
        db.execute("DROP TABLE IF EXISTS schema_migrations CASCADE")


def create_legacy_sqlite(path):
    with sqlite3.connect(path) as db:
        db.executescript(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user',
                cloud_ai_consent INTEGER NOT NULL DEFAULT 0,
                session_version INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE response_teams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                team_name TEXT UNIQUE NOT NULL, team_type TEXT NOT NULL,
                latitude REAL NOT NULL, longitude REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'Available'
            );
            CREATE TABLE incidents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL, description TEXT NOT NULL,
                category TEXT NOT NULL, severity TEXT NOT NULL,
                priority INTEGER NOT NULL, location TEXT NOT NULL,
                latitude REAL, longitude REAL,
                status TEXT NOT NULL DEFAULT 'Pending', ai_reason TEXT,
                assigned_to TEXT, created_at TEXT NOT NULL,
                estimated_time INTEGER, escalation_started_at TEXT,
                escalated_at TEXT, reporter_id INTEGER,
                reported_category TEXT, ai_category TEXT
            );
            CREATE TABLE app_settings (
                setting_key TEXT PRIMARY KEY, setting_value TEXT NOT NULL
            );
            CREATE TABLE escalation_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                incident_id INTEGER NOT NULL, event_type TEXT NOT NULL,
                message TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_user_id INTEGER, action TEXT NOT NULL,
                entity_type TEXT NOT NULL, entity_id INTEGER,
                details_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
            );
            INSERT INTO users (
                id, name, email, password, role, cloud_ai_consent, session_version
            ) VALUES (7, 'Admin', 'admin@example.test', 'hashed', 'admin', 1, 4);
            INSERT INTO response_teams VALUES (4, 'Unit A', 'Ambulance', 25.4, 68.3, 'Available');
            INSERT INTO incidents (
                id, title, description, category, severity, priority, location,
                latitude, longitude, status, ai_reason, assigned_to, created_at,
                estimated_time, escalation_started_at, escalated_at, reporter_id,
                reported_category, ai_category
            ) VALUES (
                12, 'Test incident', 'A test incident description', 'Medical',
                'High', 70, 'Hyderabad', 25.4, 68.3, 'Pending', 'test reason',
                NULL, '2026-12-03 12:00', NULL, NULL, NULL, 7, 'Medical', 'Medical'
            );
            INSERT INTO app_settings VALUES ('demo_incidents_seeded', '1');
            INSERT INTO escalation_history VALUES (
                3, 12, 'TIMER_STARTED', 'Timer started', '2026-12-03T12:00:00'
            );
            INSERT INTO audit_events VALUES (
                9, 7, 'incident.created', 'incident', 12, '{}',
                '2026-12-03T12:00:00'
            );
            CREATE TABLE password_reset_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL, token_hash TEXT NOT NULL UNIQUE,
                expires_at TEXT NOT NULL, used_at TEXT, created_at TEXT NOT NULL
            );
            INSERT INTO password_reset_tokens VALUES (
                6, 7, 'test-token-hash', '2026-12-30T12:00:00', NULL, '2026-12-21T12:00:00'
            );
            CREATE TABLE notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL, incident_id INTEGER,
                notification_type TEXT NOT NULL, title TEXT NOT NULL,
                message TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            INSERT INTO notifications VALUES (
                5, 7, 12, 'incident.updated', 'Status updated',
                'Incident assigned', 0, '2026-12-03T12:01:00'
            );
            """
        )


def test_migration_copies_data_preserves_ids_and_refuses_nonempty_target(
    tmp_path, postgres_dsn
):
    source = tmp_path / "rescueiq.db"
    create_legacy_sqlite(source)

    copied = migrate(source, postgres_dsn)

    assert copied == {
        "users": 1,
        "password_reset_tokens": 1,
        "response_teams": 1,
        "incidents": 1,
        "app_settings": 1,
        "escalation_history": 1,
        "audit_events": 1,
        "notifications": 1,
    }

    with psycopg.connect(postgres_dsn) as db:
        assert db.execute(
            "SELECT id, email, role FROM users"
        ).fetchone() == (7, "admin@example.test", "admin")
        assert db.execute(
            "SELECT cloud_ai_consent, session_version FROM users WHERE id=7"
        ).fetchone() == (1, 4)
        assert db.execute(
            "SELECT id, title, reporter_id FROM incidents"
        ).fetchone() == (12, "Test incident", 7)
        assert db.execute(
            "SELECT incident_id, event_type FROM escalation_history"
        ).fetchone() == (12, "TIMER_STARTED")
        assert db.execute(
            "SELECT id, action, entity_id FROM audit_events"
        ).fetchone() == (9, "incident.created", 12)
        assert db.execute(
            "SELECT id, user_id, incident_id, is_read FROM notifications"
        ).fetchone() == (5, 7, 12, 0)
        assert db.execute(
            "SELECT id, user_id, token_hash, used_at FROM password_reset_tokens"
        ).fetchone() == (6, 7, "test-token-hash", None)

        # Identity sequences are advanced beyond preserved legacy IDs.
        inserted = db.execute(
            """
            INSERT INTO users(name, email, password, role)
            VALUES ('Next', 'next@example.test', 'hash', 'user')
            RETURNING id
            """
        ).fetchone()[0]
        assert inserted > 7

    # A second run must not overwrite or duplicate target data.
    with pytest.raises(RuntimeError, match="already contains"):
        migrate(source, postgres_dsn)

    # Source remains readable and retains its original row counts.
    with sqlite3.connect(source) as db:
        assert db.execute("SELECT COUNT(*) FROM incidents").fetchone()[0] == 1


def test_migration_requires_core_sqlite_tables(tmp_path, postgres_dsn):
    source = tmp_path / "incomplete.db"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")

    with pytest.raises(RuntimeError, match="missing required tables"):
        migrate(source, postgres_dsn)
