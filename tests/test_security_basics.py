import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from app import app


def csrf_token(client, page="/login"):
    html = client.get(page).get_data(as_text=True)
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
    assert client.get("/api/dashboard-data").status_code == 200
    assert client.get("/api/teams").status_code == 200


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


def test_production_refuses_to_start_without_secret_key():
    repo_root = Path(__file__).resolve().parents[1]
    temp_dir = tempfile.mkdtemp(prefix="rescueiq-prod-config-")
    env = os.environ.copy()
    env.update(
        {
            "RESCUEIQ_ENV": "production",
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
