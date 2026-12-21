import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from app import app, limiter


@pytest.fixture(autouse=True)
def isolate_rate_limit_storage():
    # Every test starts with a clean in-memory rate-limit store. This prevents
    # unrelated authentication tests sharing one test-client IP from tripping
    # the deliberately strict production-facing login threshold.
    limiter.reset()
    yield
    limiter.reset()


def csrf_token(client, page="/login", environ_base=None):
    request_options = (
        {"environ_base": environ_base} if environ_base is not None else {}
    )
    html = client.get(page, **request_options).get_data(as_text=True)
    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert match, "CSRF token meta tag missing"
    return match.group(1)


def test_csrf_rejects_missing_token():
    response = app.test_client().post(
        "/login", data={"email": "nobody@example.org", "password": "bad"}
    )
    assert response.status_code == 400


def test_session_cookie_security_defaults():
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_sqlite_foreign_keys_are_enabled():
    from app import connect
    from drone_rescue import db_connect

    with connect() as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with db_connect() as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_debug_is_not_enabled_by_default():
    assert os.environ.get("FLASK_DEBUG") == "0"
    assert app.debug is False


def test_dashboard_requires_login():
    response = app.test_client().get("/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_admin_can_access_dashboard_after_login():
    client = app.test_client()
    token = csrf_token(client, "/login")
    response = client.post(
        "/login",
        data={
            "csrf_token": token,
            "email": os.environ["RESCUEIQ_ADMIN_EMAIL"],
            "password": os.environ["RESCUEIQ_ADMIN_PASSWORD"],
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with client.session_transaction() as session_data:
        assert session_data.permanent is True
    dashboard_response = client.get("/api/dashboard-data")
    assert dashboard_response.status_code == 200
    assert dashboard_response.headers["Cache-Control"] == "no-store, max-age=0"
    teams_response = client.get("/api/teams")
    assert teams_response.status_code == 200
    assert teams_response.headers["Cache-Control"] == "no-store, max-age=0"
    incidents_response = client.get("/api/incidents")
    assert incidents_response.status_code == 200
    assert incidents_response.headers["Cache-Control"] == "no-store, max-age=0"
    audit_response = client.get("/api/audit-events")
    assert audit_response.status_code == 200
    assert audit_response.headers["Cache-Control"] == "no-store, max-age=0"
    assert isinstance(audit_response.get_json()["events"], list)
    assert client.get("/api/audit-events?limit=201").status_code == 400


def test_regular_user_cannot_access_admin_api():
    client = app.test_client()
    register_token = csrf_token(client, "/register")
    register = client.post(
        "/register",
        data={
            "csrf_token": register_token,
            "name": "Test Citizen",
            "email": "citizen-test@rescueiq.local",
            "password": "Citizen-Test-Password-123!",
        },
        follow_redirects=True,
    )
    assert register.status_code == 200

    login_token = csrf_token(client, "/login")
    login = client.post(
        "/login",
        data={
            "csrf_token": login_token,
            "email": "citizen-test@rescueiq.local",
            "password": "Citizen-Test-Password-123!",
        },
    )
    assert login.status_code == 302
    response = client.get("/api/dashboard-data")
    assert response.status_code == 302
    assert client.get("/api/teams").status_code == 302
    assert client.get("/api/audit-events").status_code == 302


def test_report_uses_ai_category_when_citizen_leaves_category_blank():
    client = app.test_client()
    register_token = csrf_token(client, "/register")
    client.post(
        "/register",
        data={
            "csrf_token": register_token,
            "name": "Report Test Citizen",
            "email": "report-test@rescueiq.local",
            "password": "Report-Test-Password-123!",
        },
    )

    login_token = csrf_token(client, "/login")
    client.post(
        "/login",
        data={
            "csrf_token": login_token,
            "email": "report-test@rescueiq.local",
            "password": "Report-Test-Password-123!",
        },
    )

    report_token = csrf_token(client, "/report")
    response = client.post(
        "/report",
        data={
            "csrf_token": report_token,
            "title": "Shop fire report",
            "description": "A fire is burning in a shop and thick smoke is visible.",
            "location": "Test Street",
            "category": "",
            "latitude": "25.3960",
            "longitude": "68.3578",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200

    with app.app_context():
        from app import connect
        with connect() as db:
            user = db.execute(
                "SELECT id FROM users WHERE email=?",
                ("report-test@rescueiq.local",),
            ).fetchone()
            incident = db.execute(
                """
                SELECT category, reported_category, ai_category
                FROM incidents
                WHERE reporter_id=?
                ORDER BY id DESC LIMIT 1
                """,
                (user["id"],),
            ).fetchone()

    assert incident is not None
    assert incident["reported_category"] is None
    assert incident["ai_category"] == "Fire"
    assert incident["category"] == "Fire"


def test_busy_response_team_cannot_be_assigned_twice():
    client = app.test_client()
    login_token = csrf_token(client, "/login")
    client.post(
        "/login",
        data={
            "csrf_token": login_token,
            "email": os.environ["RESCUEIQ_ADMIN_EMAIL"],
            "password": os.environ["RESCUEIQ_ADMIN_PASSWORD"],
        },
    )

    with app.app_context():
        from app import connect
        with connect() as db:
            team = db.execute(
                "SELECT team_name FROM response_teams WHERE team_name=?",
                ("Response Team C",),
            ).fetchone()
            assert team is not None
            first_id = db.execute(
                """
                INSERT INTO incidents(
                    title, description, category, severity, priority,
                    location, status, assigned_to, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "Existing active medical incident",
                    "Test fixture for team allocation.",
                    "Medical", "High", 78, "Test Area",
                    "Assigned", team["team_name"], "2026-12-03 10:00",
                ),
            ).lastrowid
            second_id = db.execute(
                """
                INSERT INTO incidents(
                    title, description, category, severity, priority,
                    location, status, assigned_to, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "Second medical incident",
                    "Test fixture for duplicate assignment.",
                    "Medical", "High", 78, "Another Test Area",
                    "Pending", None, "2026-12-03 10:01",
                ),
            ).lastrowid

    update_token = csrf_token(client, f"/incident/{second_id}")
    response = client.post(
        f"/incident/{second_id}/update",
        data={
            "csrf_token": update_token,
            "status": "Assigned",
            "assigned_to": "Response Team C",
        },
    )
    assert response.status_code == 302

    with app.app_context():
        from app import connect
        with connect() as db:
            first = db.execute(
                "SELECT assigned_to FROM incidents WHERE id=?", (first_id,)
            ).fetchone()
            second = db.execute(
                "SELECT assigned_to FROM incidents WHERE id=?", (second_id,)
            ).fetchone()
    assert first["assigned_to"] == "Response Team C"
    assert second["assigned_to"] is None


def test_drone_scan_rejects_coordinates_outside_mission_boundary():
    client = app.test_client()
    login_token = csrf_token(client, "/login")
    client.post(
        "/login",
        data={
            "csrf_token": login_token,
            "email": os.environ["RESCUEIQ_ADMIN_EMAIL"],
            "password": os.environ["RESCUEIQ_ADMIN_PASSWORD"],
        },
    )

    token = csrf_token(client, "/drone-rescue")
    mission_response = client.post(
        "/api/drone/mission",
        json={
            "title": "Boundary validation test",
            "disaster": "Building Collapse",
            "lat": 25.3960,
            "lng": 68.3578,
            "radius_m": 100,
        },
        headers={"X-CSRFToken": token},
    )
    assert mission_response.status_code == 200
    mission = mission_response.get_json()["mission"]
    drone_id = mission["drones"][0]["id"]

    scan_response = client.post(
        "/api/drone/scan",
        json={
            "mission_id": mission["id"],
            "drone_id": drone_id,
            "lat": 25.5,
            "lng": 68.5,
        },
        headers={"X-CSRFToken": token},
    )
    assert scan_response.status_code == 400
    assert "mission boundary" in scan_response.get_json()["message"]


def test_report_without_coordinates_is_saved_pending():
    client = app.test_client()
    token = csrf_token(client, "/login")
    client.post("/login", data={"csrf_token": token, "email": os.environ["RESCUEIQ_ADMIN_EMAIL"], "password": os.environ["RESCUEIQ_ADMIN_PASSWORD"]})
    token = csrf_token(client, "/report")
    response = client.post("/report", data={
        "csrf_token": token,
        "title": "Manual location report",
        "description": "A fire is reported near the market.",
        "location": "Market Street",
        "category": "Fire",
        "latitude": "",
        "longitude": "",
    }, follow_redirects=True)
    assert response.status_code == 200
    with app.app_context():
        from app import connect
        with connect() as db:
            row = db.execute("SELECT latitude, longitude, status, assigned_to FROM incidents ORDER BY id DESC LIMIT 1").fetchone()
    assert row["latitude"] is None
    assert row["longitude"] is None
    assert row["status"] == "Pending"
    assert row["assigned_to"] is None


def test_production_direct_script_entrypoint_refuses_dev_server():
    repo_root = Path(__file__).resolve().parents[1]
    temp_dir = tempfile.mkdtemp(prefix="rescueiq-prod-server-")
    env = os.environ.copy()
    env.update(
        {
            "RESCUEIQ_ENV": "production",
            "RESCUEIQ_RATE_LIMIT_STORAGE_URI": "redis://localhost:6379/0",
            "RESCUEIQ_DEMO_MODE": "0",
            "SECRET_KEY": "test-production-secret-key-for-entrypoint-check",
            "RESCUEIQ_ADMIN_EMAIL": "bootstrap@example.org",
            "RESCUEIQ_ADMIN_PASSWORD": "Long-Test-Password-123!",
            "RESCUEIQ_DB_PATH": str(Path(temp_dir) / "main.db"),
            "RESCUEIQ_BUTTERFLY_DB_PATH": str(Path(temp_dir) / "butterfly.db"),
            "RESCUEIQ_DRONE_DB_PATH": str(Path(temp_dir) / "drone.db"),
        }
    )
    result = subprocess.run(
        [sys.executable, "app.py"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "Do not use Flask's development server in production" in result.stderr


def test_drone_mission_rejects_unknown_disaster_type():
    client = app.test_client()
    login_token = csrf_token(client, "/login")
    client.post(
        "/login",
        data={
            "csrf_token": login_token,
            "email": os.environ["RESCUEIQ_ADMIN_EMAIL"],
            "password": os.environ["RESCUEIQ_ADMIN_PASSWORD"],
        },
    )
    token = csrf_token(client, "/drone-rescue")
    response = client.post(
        "/api/drone/mission",
        json={
            "title": "Invalid category test",
            "disaster": "<script>alert(1)</script>",
            "lat": 25.3960,
            "lng": 68.3578,
            "radius_m": 500,
        },
        headers={"X-CSRFToken": token},
    )
    assert response.status_code == 400
    assert "valid simulation disaster" in response.get_json()["message"]


def test_production_requires_an_administrator_account():
    repo_root = Path(__file__).resolve().parents[1]
    temp_dir = tempfile.mkdtemp(prefix="rescueiq-no-admin-")
    env = os.environ.copy()
    env.update(
        {
            "RESCUEIQ_ENV": "production",
            "RESCUEIQ_RATE_LIMIT_STORAGE_URI": "redis://localhost:6379/0",
            "RESCUEIQ_DEMO_MODE": "0",
            "SECRET_KEY": "test-production-secret-key-for-admin-check",
            "RESCUEIQ_DB_PATH": str(Path(temp_dir) / "main.db"),
            "RESCUEIQ_BUTTERFLY_DB_PATH": str(Path(temp_dir) / "butterfly.db"),
            "RESCUEIQ_DRONE_DB_PATH": str(Path(temp_dir) / "drone.db"),
        }
    )
    env.pop("RESCUEIQ_ADMIN_EMAIL", None)
    env.pop("RESCUEIQ_ADMIN_PASSWORD", None)
    result = subprocess.run(
        [sys.executable, "-c", "import app"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "requires at least one administrator account" in result.stderr


def test_production_rejects_short_secret_key():
    repo_root = Path(__file__).resolve().parents[1]
    temp_dir = tempfile.mkdtemp(prefix="rescueiq-short-secret-")
    env = os.environ.copy()
    env.update(
        {
            "RESCUEIQ_ENV": "production",
            "RESCUEIQ_RATE_LIMIT_STORAGE_URI": "redis://localhost:6379/0",
            "RESCUEIQ_DEMO_MODE": "0",
            "SECRET_KEY": "too-short",
            "RESCUEIQ_ADMIN_EMAIL": "bootstrap@example.org",
            "RESCUEIQ_ADMIN_PASSWORD": "Long-Test-Password-123!",
            "RESCUEIQ_DB_PATH": str(Path(temp_dir) / "main.db"),
            "RESCUEIQ_BUTTERFLY_DB_PATH": str(Path(temp_dir) / "butterfly.db"),
            "RESCUEIQ_DRONE_DB_PATH": str(Path(temp_dir) / "drone.db"),
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", "import app"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "at least 32 characters" in result.stderr


def test_production_refuses_demo_mode():
    repo_root = Path(__file__).resolve().parents[1]
    temp_dir = tempfile.mkdtemp(prefix="rescueiq-demo-mode-")
    env = os.environ.copy()
    env.update(
        {
            "RESCUEIQ_ENV": "production",
            "RESCUEIQ_RATE_LIMIT_STORAGE_URI": "redis://localhost:6379/0",
            "RESCUEIQ_DEMO_MODE": "1",
            "SECRET_KEY": "test-production-secret-key-for-config-check",
            "RESCUEIQ_DB_PATH": str(Path(temp_dir) / "main.db"),
            "RESCUEIQ_BUTTERFLY_DB_PATH": str(Path(temp_dir) / "butterfly.db"),
            "RESCUEIQ_DRONE_DB_PATH": str(Path(temp_dir) / "drone.db"),
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", "import app"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "RESCUEIQ_DEMO_MODE must be disabled" in result.stderr


def test_production_refuses_to_start_without_secret_key():
    repo_root = Path(__file__).resolve().parents[1]
    temp_dir = tempfile.mkdtemp(prefix="rescueiq-prod-config-")
    env = os.environ.copy()
    env.update(
        {
            "RESCUEIQ_ENV": "production",
            "RESCUEIQ_RATE_LIMIT_STORAGE_URI": "redis://localhost:6379/0",
            "RESCUEIQ_DEMO_MODE": "0",
            "FLASK_DEBUG": "0",
            "RESCUEIQ_DB_PATH": str(Path(temp_dir) / "main.db"),
            "RESCUEIQ_BUTTERFLY_DB_PATH": str(Path(temp_dir) / "butterfly.db"),
            "RESCUEIQ_DRONE_DB_PATH": str(Path(temp_dir) / "drone.db"),
            "RESCUEIQ_ADMIN_EMAIL": "bootstrap@example.org",
            "RESCUEIQ_ADMIN_PASSWORD": "Long-Test-Password-123!",
        }
    )
    env.pop("SECRET_KEY", None)
    result = subprocess.run(
        [sys.executable, "-c", "import app"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "SECRET_KEY must be configured" in result.stderr


def test_incident_lifecycle_writes_persistent_audit_events():
    client = app.test_client()
    token = csrf_token(client, "/login")
    login = client.post(
        "/login",
        data={
            "csrf_token": token,
            "email": os.environ["RESCUEIQ_ADMIN_EMAIL"],
            "password": os.environ["RESCUEIQ_ADMIN_PASSWORD"],
        },
    )
    assert login.status_code == 302

    token = csrf_token(client, "/report")
    report = client.post(
        "/report",
        data={
            "csrf_token": token,
            "title": "Audit trail test incident",
            "description": "Smoke is visible near the test building.",
            "location": "Audit Test Street",
            "category": "Fire",
            "latitude": "",
            "longitude": "",
        },
    )
    assert report.status_code == 302

    with app.app_context():
        from app import connect
        with connect() as db:
            incident = db.execute(
                "SELECT id FROM incidents WHERE title=? ORDER BY id DESC LIMIT 1",
                ("Audit trail test incident",),
            ).fetchone()
            assert incident is not None
            incident_id = incident["id"]
            created_event = db.execute(
                """SELECT action, entity_id FROM audit_events
                   WHERE action='incident.created' AND entity_id=?""",
                (incident_id,),
            ).fetchone()
            assert created_event is not None

    token = csrf_token(client, f"/incident/{incident_id}")
    update = client.post(
        f"/incident/{incident_id}/update",
        data={
            "csrf_token": token,
            "status": "In Progress",
            "assigned_to": "",
        },
    )
    assert update.status_code == 302

    token = csrf_token(client, f"/incident/{incident_id}")
    delete = client.post(
        f"/admin/incidents/{incident_id}/delete",
        data={"csrf_token": token},
    )
    assert delete.status_code == 302

    with app.app_context():
        from app import connect
        with connect() as db:
            assert db.execute(
                "SELECT id FROM incidents WHERE id=?", (incident_id,)
            ).fetchone() is None
            actions = {
                row["action"]
                for row in db.execute(
                    "SELECT action FROM audit_events WHERE entity_id=?",
                    (incident_id,),
                ).fetchall()
            }
    assert "incident.created" in actions
    assert "incident.updated" in actions
    assert "incident.deleted" in actions


def test_baseline_http_security_headers_are_present():
    response = app.test_client().get("/health/live")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "geolocation=(self)" in response.headers["Permissions-Policy"]
    assert "camera=()" in response.headers["Permissions-Policy"]


def test_admin_role_revocation_takes_effect_without_relogin():
    client = app.test_client()
    token = csrf_token(client, "/login")
    login = client.post(
        "/login",
        data={
            "csrf_token": token,
            "email": os.environ["RESCUEIQ_ADMIN_EMAIL"],
            "password": os.environ["RESCUEIQ_ADMIN_PASSWORD"],
        },
    )
    assert login.status_code == 302
    assert client.get("/api/dashboard-data").status_code == 200

    with app.app_context():
        from app import connect
        with connect() as db:
            db.execute(
                "UPDATE users SET role='user' WHERE email=?",
                (os.environ["RESCUEIQ_ADMIN_EMAIL"],),
            )

    response = client.get("/api/dashboard-data")
    assert response.status_code == 302
    with client.session_transaction() as session_data:
        assert session_data["role"] == "user"

    # Restore the shared test administrator for later tests in this module.
    with app.app_context():
        from app import connect
        with connect() as db:
            db.execute(
                "UPDATE users SET role='admin' WHERE email=?",
                (os.environ["RESCUEIQ_ADMIN_EMAIL"],),
            )


def test_deleted_account_session_is_invalidated():
    client = app.test_client()
    token = csrf_token(client, "/register")
    client.post(
        "/register",
        data={
            "csrf_token": token,
            "name": "Session Revocation Test",
            "email": "session-revocation@rescueiq.local",
            "password": "Session-Revocation-Password-123!",
        },
    )
    token = csrf_token(client, "/login")
    client.post(
        "/login",
        data={
            "csrf_token": token,
            "email": "session-revocation@rescueiq.local",
            "password": "Session-Revocation-Password-123!",
        },
    )

    with app.app_context():
        from app import connect
        with connect() as db:
            db.execute(
                "DELETE FROM users WHERE email=?",
                ("session-revocation@rescueiq.local",),
            )

    response = client.get("/my-reports")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    with client.session_transaction() as session_data:
        assert "user_id" not in session_data


def test_registration_rejects_invalid_or_oversized_identity_fields():
    client = app.test_client()
    token = csrf_token(client, "/register")
    response = client.post(
        "/register",
        data={
            "csrf_token": token,
            "name": "Invalid Email User",
            "email": "not-an-email",
            "password": "Valid-Password-123!",
        },
    )
    assert response.status_code == 200
    with app.app_context():
        from app import connect
        with connect() as db:
            assert db.execute(
                "SELECT id FROM users WHERE email='not-an-email'"
            ).fetchone() is None


def test_incident_report_rejects_oversized_fields():
    client = app.test_client()
    token = csrf_token(client, "/login")
    client.post(
        "/login",
        data={
            "csrf_token": token,
            "email": os.environ["RESCUEIQ_ADMIN_EMAIL"],
            "password": os.environ["RESCUEIQ_ADMIN_PASSWORD"],
        },
    )
    token = csrf_token(client, "/report")
    response = client.post(
        "/report",
        data={
            "csrf_token": token,
            "title": "T" * 101,
            "description": "A valid incident description that is long enough.",
            "location": "Test Location",
            "category": "Fire",
            "latitude": "",
            "longitude": "",
        },
    )
    assert response.status_code == 200
    with app.app_context():
        from app import connect
        with connect() as db:
            assert db.execute(
                "SELECT id FROM incidents WHERE title=?", ("T" * 101,)
            ).fetchone() is None


def test_request_body_size_limit_is_configured():
    assert app.config["MAX_CONTENT_LENGTH"] == 1024 * 1024


def test_login_endpoint_rate_limits_repeated_failed_attempts():
    client = app.test_client()
    isolated_ip = {"REMOTE_ADDR": "203.0.113.77"}
    token = csrf_token(client, environ_base=isolated_ip)
    responses = [
        client.post(
            "/login",
            data={
                "csrf_token": token,
                "email": "unknown-rate-limit@example.org",
                "password": "incorrect-password",
            },
            environ_base=isolated_ip,
        )
        for _ in range(6)
    ]
    assert [response.status_code for response in responses[:5]] == [200] * 5
    assert responses[5].status_code == 429
    assert "Retry-After" in responses[5].headers


def test_registration_endpoint_rate_limits_repeated_attempts():
    client = app.test_client()
    isolated_ip = {"REMOTE_ADDR": "203.0.113.78"}
    token = csrf_token(client, "/register", environ_base=isolated_ip)
    responses = [
        client.post(
            "/register",
            data={
                "csrf_token": token,
                "name": f"Rate Limit User {index}",
                "email": f"rate-limit-user-{index}@example.org",
                "password": "Rate-Limit-Password-123!",
            },
            environ_base=isolated_ip,
        )
        for index in range(6)
    ]
    assert all(response.status_code != 429 for response in responses[:5])
    assert responses[5].status_code == 429
    assert "Retry-After" in responses[5].headers


def test_production_requires_shared_redis_rate_limit_storage():
    repo_root = Path(__file__).resolve().parents[1]
    temp_dir = tempfile.mkdtemp(prefix="rescueiq-rate-limit-storage-")
    env = os.environ.copy()
    env.update(
        {
            "RESCUEIQ_ENV": "production",
            "RESCUEIQ_DEMO_MODE": "0",
            "SECRET_KEY": "test-production-secret-key-for-rate-limit-check",
            "RESCUEIQ_ADMIN_EMAIL": "bootstrap@example.org",
            "RESCUEIQ_ADMIN_PASSWORD": "Long-Test-Password-123!",
            "RESCUEIQ_DB_PATH": str(Path(temp_dir) / "main.db"),
            "RESCUEIQ_BUTTERFLY_DB_PATH": str(Path(temp_dir) / "butterfly.db"),
            "RESCUEIQ_DRONE_DB_PATH": str(Path(temp_dir) / "drone.db"),
        }
    )
    env.pop("RESCUEIQ_RATE_LIMIT_STORAGE_URI", None)
    result = subprocess.run(
        [sys.executable, "-c", "import app"],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "requires RESCUEIQ_RATE_LIMIT_STORAGE_URI" in result.stderr



def test_role_revocation_blocks_simulation_blueprint_routes_immediately():
    client = app.test_client()
    token = csrf_token(client, "/login")
    login = client.post(
        "/login",
        data={
            "csrf_token": token,
            "email": os.environ["RESCUEIQ_ADMIN_EMAIL"],
            "password": os.environ["RESCUEIQ_ADMIN_PASSWORD"],
        },
    )
    assert login.status_code == 302

    with app.app_context():
        from app import connect
        with connect() as db:
            admin_id = db.execute(
                "SELECT id FROM users WHERE email=?",
                (os.environ["RESCUEIQ_ADMIN_EMAIL"],),
            ).fetchone()["id"]
            db.execute("UPDATE users SET role='user' WHERE id=?", (admin_id,))

    assert client.get("/drone-rescue").status_code == 302
    assert client.get("/butterfly-effect").status_code == 302
    assert client.get("/api/drone/history").status_code == 302
    assert client.get("/api/butterfly/history").status_code == 302



def _test_admin_client():
    client = app.test_client()
    with app.app_context():
        from app import connect
        with connect() as db:
            admin = db.execute(
                "SELECT id FROM users WHERE email=?",
                (os.environ["RESCUEIQ_ADMIN_EMAIL"],),
            ).fetchone()
            assert admin is not None
            db.execute("UPDATE users SET role='admin' WHERE id=?", (admin["id"],))
    with client.session_transaction() as session_data:
        session_data["user_id"] = admin["id"]
        session_data["role"] = "admin"
        session_data["name"] = "Test Admin"
    return client


def test_cloud_ai_consent_copy_discloses_actual_providers():
    client = _test_admin_client()

    report = client.get("/report")
    profile = client.get("/profile")
    privacy = client.get("/privacy")

    assert report.status_code == 200
    assert profile.status_code == 200
    assert privacy.status_code == 200

    # Incident analysis prefers Gemini, with a legacy OpenAI fallback only
    # when Gemini is not configured. The in-app assistant is Gemini-only.
    assert b"Google Gemini" in report.data
    assert b"legacy OpenAI provider" in report.data
    assert b"Google Gemini" in profile.data
    assert b"legacy OpenAI provider" in profile.data
    assert b"GEMINI_API_KEY" in privacy.data
    assert b"OPENAI_API_KEY" in privacy.data
    assert b"Nominatim" in report.data
    assert b"Nominatim" in privacy.data
    assert b"OpenStreetMap" in privacy.data
    assert b"Overpass" in privacy.data



def test_ai_and_simulation_json_endpoints_reject_non_object_payloads():
    client = _test_admin_client()

    token = csrf_token(client, "/dashboard")
    headers = {"X-CSRFToken": token}
    endpoints = [
        "/api/ai/assist",
        "/api/butterfly/analyze",
        "/api/butterfly/compare",
        "/api/drone/mission",
        "/api/drone/scan",
        "/api/drone/complete",
    ]
    for endpoint in endpoints:
        response = client.post(endpoint, json=["not", "an", "object"], headers=headers)
        assert response.status_code == 400, endpoint
        assert response.is_json, endpoint

    unhashable_scenario = client.post(
        "/api/butterfly/compare",
        json={"scenario_a": ["Flood"], "scenario_b": "Fire"},
        headers=headers,
    )
    assert unhashable_scenario.status_code == 400
    assert unhashable_scenario.is_json



def test_gemini_emergency_validation_parses_provider_json(monkeypatch):
    import requests
    import app as rescueiq_module

    monkeypatch.setenv("GEMINI_API_KEY", "unit-test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [{
                    "content": {
                        "parts": [{"text": '{"is_emergency": true, "reason": "A person is being attacked."}'}]
                    }
                }]
            }

    def fake_post(url, headers, json, timeout):
        assert url.endswith("/models/gemini-3.5-flash-lite:generateContent")
        assert headers["x-goog-api-key"] == "unit-test-gemini-key"
        assert json["generationConfig"]["responseMimeType"] == "application/json"
        assert "Title:" in json["contents"][0]["parts"][0]["text"]
        assert timeout == 12
        return FakeResponse()

    monkeypatch.setattr(requests, "post", fake_post)
    assert rescueiq_module._gemini_validate_emergency_report(
        "Emergency", "A person is being attacked."
    ) is True


def test_gemini_incident_analysis_validates_and_maps_assessment(monkeypatch):
    import requests
    import app as rescueiq_module

    monkeypatch.setenv("GEMINI_API_KEY", "unit-test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [{
                    "content": {
                        "parts": [{
                            "text": (
                                '{"category":"Security","severity":"High",'
                                '"reason":"Possible assault","summary":"People are fighting",'
                                '"language_detected":"Roman Urdu","needs_clarification":false,'
                                '"clarification_question":""}'
                            )
                        }]
                    }
                }]
            }

    def fake_post(url, headers, json, timeout):
        assert url.endswith("/models/gemini-3.5-flash-lite:generateContent")
        assert headers["x-goog-api-key"] == "unit-test-gemini-key"
        assert json["generationConfig"]["responseMimeType"] == "application/json"
        return FakeResponse()

    monkeypatch.setattr(requests, "post", fake_post)
    result = rescueiq_module._gemini_cloud_analyze_incident(
        "Do log lar rahe hain."
    )
    assert result is not None
    category, severity, score, reason = result
    assert (category, severity, score) == ("Security", "High", 78)
    assert "Roman Urdu" in reason


def test_gemini_validation_fails_closed_to_local_fallback_without_key(monkeypatch):
    import app as rescueiq_module

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert rescueiq_module._gemini_validate_emergency_report(
        "Unrelated", "This is a normal question."
    ) is None


def test_csv_export_neutralizes_spreadsheet_formula_cells():
    from app import connect

    with connect() as db:
        db.execute("""
            INSERT INTO incidents(
                title, description, category, severity, priority, location,
                status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            "=HYPERLINK(\"https://example.invalid\",\"click\")",
            "CSV formula injection regression test.",
            "Other", "Low", 25, "+SUM(1,1)", "Pending", "2026-12-21 12:00"
        ))

    client = app.test_client()
    with client.session_transaction() as session_data:
        session_data["user_id"] = 1
        session_data["role"] = "admin"
        session_data["name"] = "Test Admin"

    response = client.get("/admin/reports.csv")
    assert response.status_code == 200
    import csv
    from io import StringIO
    rows = list(csv.reader(StringIO(response.get_data(as_text=True))))
    assert any(row[1].startswith("'=HYPERLINK(") for row in rows[1:])
    assert any(row[6].startswith("'+SUM(") for row in rows[1:])

def test_citizen_report_endpoint_is_rate_limited_per_account():
    client = _test_admin_client()
    token = csrf_token(client, "/report")

    # Invalid form bodies stop before Gemini or incident creation, while still
    # exercising the route-level abuse limit on repeated authenticated POSTs.
    for _ in range(10):
        response = client.post("/report", data={"csrf_token": token})
        assert response.status_code == 200

    blocked = client.post("/report", data={"csrf_token": token})
    assert blocked.status_code == 429


def test_gemini_assistant_is_rate_limited_per_account(monkeypatch):
    import app as rescueiq_module

    client = _test_admin_client()
    with client.session_transaction() as session_data:
        user_id = session_data["user_id"]
    with rescueiq_module.connect() as db:
        db.execute(
            "UPDATE users SET cloud_ai_consent=1 WHERE id=?",
            (user_id,)
        )
    monkeypatch.setattr(rescueiq_module, "_gemini_cloud_text", lambda guidance, context: "Test briefing.")
    token = csrf_token(client, "/dashboard")
    headers = {"X-CSRFToken": token}
    payload = {"feature": "incident", "context": "A simulated incident summary."}

    for _ in range(20):
        response = client.post("/api/ai/assist", json=payload, headers=headers)
        assert response.status_code == 200

    blocked = client.post("/api/ai/assist", json=payload, headers=headers)
    assert blocked.status_code == 429


def test_drone_returning_unit_cannot_accept_more_scan_commands():
    from drone_rescue import db_connect

    client = _test_admin_client()
    token = csrf_token(client, "/drone-rescue")
    headers = {"X-CSRFToken": token}
    created = client.post(
        "/api/drone/mission",
        json={
            "lat": 25.3960,
            "lng": 68.3578,
            "radius_m": 500,
            "disaster": "Flood",
            "title": "Return-state security test",
        },
        headers=headers,
    )
    assert created.status_code == 200
    mission = created.get_json()["mission"]
    drone = mission["drones"][0]

    with db_connect() as db:
        db.execute(
            "UPDATE rescue_drones SET battery=20, status='Returning' WHERE id=?",
            (drone["id"],),
        )

    rejected = client.post(
        "/api/drone/scan",
        json={
            "mission_id": mission["id"],
            "drone_id": drone["id"],
            "lat": mission["center"]["lat"],
            "lng": mission["center"]["lng"],
        },
        headers=headers,
    )
    assert rejected.status_code == 409
    assert "cannot scan" in rejected.get_json()["message"]


def test_simulation_blueprint_apis_reject_regular_users():
    from app import connect
    from werkzeug.security import generate_password_hash

    with connect() as db:
        db.execute("""
            INSERT OR IGNORE INTO users(name, email, password, role)
            VALUES (?, ?, ?, ?)
        """, (
            "Simulation Access Test", "simulation-access@example.test",
            generate_password_hash("unused-test-password"), "user"
        ))
        user = db.execute(
            "SELECT id FROM users WHERE email=?",
            ("simulation-access@example.test",)
        ).fetchone()

    client = app.test_client()
    with client.session_transaction() as session_data:
        session_data["user_id"] = user["id"]
        session_data["role"] = "admin"  # Must be refreshed from the database.

    protected_paths = [
        "/api/butterfly/history",
        "/api/butterfly/analytics",
        "/api/drone/mission",
        "/api/drone/history",
    ]
    for path in protected_paths:
        response = client.get(path)
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/dashboard")