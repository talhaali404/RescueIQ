import os
import tempfile
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
TEST_DSN = os.environ.get("RESCUEIQ_POSTGRES_TEST_DSN")
if not TEST_DSN:
    pytest.skip("PostgreSQL test DSN is not configured.", allow_module_level=True)

# Configure PostgreSQL before importing app.py, whose module import initializes
# the application schema. Simulation modules keep their own isolated SQLite files.
os.environ["RESCUEIQ_DATABASE_URL"] = TEST_DSN
os.environ["RESCUEIQ_ENV"] = "development"
os.environ["RESCUEIQ_DEMO_MODE"] = "1"
os.environ["RESCUEIQ_BUTTERFLY_DB_PATH"] = os.path.join(
    tempfile.gettempdir(), f"rescueiq_butterfly_pg_test_{os.getpid()}.db"
)
os.environ["RESCUEIQ_DRONE_DB_PATH"] = os.path.join(
    tempfile.gettempdir(), f"rescueiq_drone_pg_test_{os.getpid()}.db"
)

# The migration test intentionally empties its disposable database after each
# run. Recreate the primary schema here before importing app.py, because the
# PostgreSQL runtime must never run DDL during application startup.
migration_dir = Path(__file__).resolve().parents[1] / "migrations" / "postgresql"
with psycopg.connect(TEST_DSN) as db:
    # Supabase's standard database roles are absent from the vanilla CI image.
    db.execute("CREATE ROLE anon NOLOGIN")
    db.execute("CREATE ROLE authenticated NOLOGIN")
    db.execute("CREATE ROLE service_role NOLOGIN BYPASSRLS")
    db.execute((migration_dir / "001_initial_schema.sql").read_text(encoding="utf-8"))
    db.execute((migration_dir / "003_national_emergency_network.sql").read_text(encoding="utf-8"))
    db.execute((migration_dir / "019_organization_evidence_database_fallback.sql").read_text(encoding="utf-8"))
    db.execute((migration_dir / "020_tenant_aware_runtime_rls.sql").read_text(encoding="utf-8"))
    # Match the server-only Supabase backend role grants used by the live app.
    db.execute("GRANT ALL ON ALL TABLES IN SCHEMA public TO service_role")
    db.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO service_role")
    db.execute(
        """
        INSERT INTO users(name, email, password, role)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (email) DO NOTHING
        """,
        ("CI Admin", "admin@rescueiq.local", "test-only-password-hash", "admin"),
    )

import app as rescueiq


def test_application_starts_and_readiness_uses_postgresql():
    assert rescueiq.USE_POSTGRES is True
    response = rescueiq.app.test_client().get("/health/ready")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ready"
    assert response.get_json()["features"]["evidence_validation"] == "database_fallback"


def test_postgres_rows_support_name_and_positional_access():
    with rescueiq.connect() as db:
        row = db.execute(
            "SELECT id, email, role FROM users WHERE email=?",
            ("admin@rescueiq.local",),
        ).fetchone()

    assert row is not None
    assert row["email"] == "admin@rescueiq.local"
    assert row[1] == "admin@rescueiq.local"
    assert row["role"] == "admin"
    assert row[2] == "admin"


def test_postgres_connection_context_rolls_back_on_exception():
    email = "rollback-check@example.test"

    with pytest.raises(RuntimeError, match="force rollback"):
        with rescueiq.connect() as db:
            db.execute(
                "INSERT INTO users(name, email, password, role) VALUES (?, ?, ?, ?)",
                ("Rollback", email, "not-a-real-password-hash", "user"),
            )
            raise RuntimeError("force rollback")

    with rescueiq.connect() as db:
        count = db.execute(
            "SELECT COUNT(*) FROM users WHERE email=?", (email,)
        ).fetchone()[0]
    assert count == 0


def test_postgres_generated_ids_use_returning_and_are_committed():
    with rescueiq.connect() as db:
        inserted = db.execute(
            """
            INSERT INTO incidents(
                title, description, category, severity, priority, location,
                status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING id
            """,
            (
                "PostgreSQL smoke test",
                "This record verifies the PostgreSQL runtime path.",
                "Other",
                "Low",
                10,
                "Test location",
                "Pending",
                "2026-12-03 13:00",
            ),
        )
        incident_id = inserted.fetchone()[0]

    with rescueiq.connect() as db:
        saved = db.execute(
            "SELECT id, title FROM incidents WHERE id=?", (incident_id,)
        ).fetchone()
    assert saved["id"] == incident_id
    assert saved["title"] == "PostgreSQL smoke test"



def test_postgres_uses_non_bypassrls_runtime_role():
    with rescueiq.app.test_request_context("/health/ready"):
        with rescueiq.connect() as db:
            identity = db.execute("""
                SELECT current_user AS role_name, role.rolbypassrls
                FROM pg_catalog.pg_roles AS role
                WHERE role.rolname = current_user
            """).fetchone()

    assert identity["role_name"] == "rescueiq_app_runtime"
    assert identity["rolbypassrls"] is False


def test_tenant_rls_filters_organizations_by_request_user():
    with rescueiq.app.test_request_context("/api/network/organizations"):
        with rescueiq.connect() as db:
            user_ids = []
            for suffix in ("rls-a", "rls-b"):
                user_ids.append(db.execute("""
                    INSERT INTO users(name, email, password, role)
                    VALUES (?, ?, ?, 'user') RETURNING id
                """, (suffix, f"{suffix}@example.test", "test-only-password-hash")).fetchone()[0])

            organization_ids = []
            for index, user_id in enumerate(user_ids):
                db.execute(
                    "SELECT pg_catalog.set_config('rescueiq.user_id', ?, false)",
                    (str(user_id),),
                )
                organization_id = db.execute("""
                    INSERT INTO organizations(
                        name, organization_type, province, district, contact_email,
                        created_by, created_at
                    ) VALUES (?, 'HOSPITAL', 'Sindh', 'Hyderabad', ?, ?, '2027-01-02T00:00:00+00:00')
                    RETURNING id
                """, (f"RLS Test Org {index}", f"{index}@example.test", user_id)).fetchone()[0]
                organization_ids.append(organization_id)
                db.execute("""
                    INSERT INTO organization_members(
                        organization_id, user_id, member_role, status, created_at
                    ) VALUES (?, ?, 'OWNER', 'PENDING', '2027-01-02T00:00:00+00:00')
                """, (organization_id, user_id))

            db.execute(
                "SELECT pg_catalog.set_config('rescueiq.user_id', ?, false)",
                (str(user_ids[0]),),
            )
            visible = db.execute("SELECT id FROM organizations ORDER BY id").fetchall()

    assert [row["id"] for row in visible] == [organization_ids[0]]
