import os
import re

import pyotp
import pytest

import app as rescueiq
from werkzeug.security import generate_password_hash


@pytest.fixture(autouse=True)
def reset_limiter():
    rescueiq.limiter.reset()
    yield
    rescueiq.limiter.reset()


def create_admin(email):
    with rescueiq.connect() as db:
        db.execute(
            "INSERT INTO users(name, email, password, role) VALUES (?, ?, ?, 'admin')",
            ("MFA Test Admin", email, generate_password_hash("MFA-Test-Password-123!")),
        )
        return db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()["id"]


def login(client, email):
    return client.post("/login", data={
        "email": email,
        "password": "MFA-Test-Password-123!",
    })


def test_production_admin_enrollment_and_one_time_recovery_codes(monkeypatch):
    monkeypatch.setattr(rescueiq, "ADMIN_MFA_REQUIRED", True)
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    email = "mfa-enroll@example.test"
    create_admin(email)
    client = rescueiq.app.test_client()

    response = login(client, email)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/security/mfa/setup")
    setup = client.get("/security/mfa/setup")
    assert setup.status_code == 200
    assert setup.headers["Cache-Control"] == "no-store, max-age=0"

    with rescueiq.connect() as db:
        user = db.execute("SELECT id, totp_pending_secret FROM users WHERE email=?", (email,)).fetchone()
    secret = rescueiq._unprotect_totp_secret(user["totp_pending_secret"])
    assert secret
    code = pyotp.TOTP(secret).now()
    enabled = client.post("/security/mfa/setup", data={"code": code})
    assert enabled.status_code == 200
    assert enabled.headers["Cache-Control"] == "no-store, max-age=0"
    assert b"ONE-TIME RECOVERY CODES" in enabled.data
    codes = re.findall(rb"<code>([A-F0-9]{10})</code>", enabled.data)
    assert len(codes) == 10

    with client.session_transaction() as session:
        assert session["user_id"] == user["id"]
        assert session["mfa_verified"] is True
    with rescueiq.connect() as db:
        stored = db.execute("SELECT totp_secret, totp_enabled, recovery_codes FROM users WHERE id=?", (user["id"],)).fetchone()
    assert stored["totp_enabled"] == 1
    assert stored["totp_secret"].startswith("fernet:")
    assert rescueiq._unprotect_totp_secret(stored["totp_secret"]) == secret
    assert codes[0].decode() not in stored["recovery_codes"]

    client.post("/logout")
    challenged = login(client, email)
    assert challenged.status_code == 302
    assert challenged.headers["Location"].endswith("/security/mfa/challenge")
    accepted = client.post("/security/mfa/challenge", data={"code": codes[0].decode()})
    assert accepted.status_code == 302
    with client.session_transaction() as session:
        assert session["mfa_verified"] is True

    client.post("/logout")
    login(client, email)
    rejected = client.post("/security/mfa/challenge", data={"code": codes[0].decode()})
    assert rejected.status_code == 200
    assert b"already used" in rejected.data
    with client.session_transaction() as session:
        assert "user_id" not in session


def test_totp_code_cannot_be_replayed_for_same_time_counter():
    secret = pyotp.random_base32()
    totp = pyotp.TOTP(secret)
    code = totp.now()
    accepted_counter = rescueiq._verify_totp(secret, code)
    assert accepted_counter is not None
    assert rescueiq._verify_totp(secret, code, accepted_counter) is None


def test_invalid_enrollment_code_does_not_enable_mfa(monkeypatch):
    monkeypatch.setattr(rescueiq, "ADMIN_MFA_REQUIRED", True)
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    email = "mfa-invalid@example.test"
    user_id = create_admin(email)
    client = rescueiq.app.test_client()
    login(client, email)
    client.get("/security/mfa/setup")
    response = client.post("/security/mfa/setup", data={"code": "000000"})
    assert response.status_code == 302
    with rescueiq.connect() as db:
        user = db.execute("SELECT totp_enabled FROM users WHERE id=?", (user_id,)).fetchone()
    assert user["totp_enabled"] == 0


def test_regular_users_are_not_forced_to_enroll_in_admin_mfa(monkeypatch):
    monkeypatch.setattr(rescueiq, "ADMIN_MFA_REQUIRED", True)
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    email = "mfa-citizen@example.test"
    with rescueiq.connect() as db:
        db.execute(
            "INSERT INTO users(name, email, password, role) VALUES (?, ?, ?, 'user')",
            ("Citizen", email, generate_password_hash("MFA-Test-Password-123!")),
        )
    client = rescueiq.app.test_client()
    response = login(client, email)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/dashboard")
    with client.session_transaction() as session:
        assert session["user_id"]
        assert "mfa_pending_user_id" not in session


def test_offline_mfa_reset_clears_factor_and_writes_audit_event():
    from scripts.reset_admin_mfa import reset_admin_mfa

    email = "mfa-operator-reset@example.test"
    user_id = create_admin(email)
    with rescueiq.connect() as db:
        db.execute("""
            UPDATE users SET totp_secret=?, totp_pending_secret=?, totp_enabled=1,
                totp_last_counter=12345, recovery_codes='[]' WHERE id=?
        """, (rescueiq._protect_totp_secret(pyotp.random_base32()), "pending", user_id))

    assert reset_admin_mfa(email) is True
    with rescueiq.connect() as db:
        user = db.execute("SELECT totp_secret, totp_pending_secret, totp_enabled, totp_last_counter, recovery_codes FROM users WHERE id=?", (user_id,)).fetchone()
        event = db.execute("SELECT action, details_json FROM audit_events WHERE entity_id=? AND action='security.mfa_operator_reset'", (user_id,)).fetchone()
    assert user["totp_secret"] is None
    assert user["totp_pending_secret"] is None
    assert user["totp_enabled"] == 0
    assert user["totp_last_counter"] is None
    assert user["recovery_codes"] is None
    assert event is not None
    assert event["action"] == "security.mfa_operator_reset"
    assert reset_admin_mfa("missing-admin@example.test") is False


def test_totp_challenge_accepts_a_code_once_and_blocks_replay(monkeypatch):
    monkeypatch.setattr(rescueiq, "ADMIN_MFA_REQUIRED", True)
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    email = "mfa-totp-challenge@example.test"
    user_id = create_admin(email)
    secret = pyotp.random_base32()
    with rescueiq.connect() as db:
        db.execute("UPDATE users SET totp_secret=?, totp_enabled=1, totp_last_counter=NULL, recovery_codes=? WHERE id=?", (rescueiq._protect_totp_secret(secret), rescueiq._hash_recovery_codes([]), user_id))

    client = rescueiq.app.test_client()
    response = login(client, email)
    assert response.headers["Location"].endswith("/security/mfa/challenge")
    code = pyotp.TOTP(secret).now()
    accepted = client.post("/security/mfa/challenge", data={"code": code})
    assert accepted.status_code == 302
    assert accepted.headers["Location"].endswith("/dashboard")
    with client.session_transaction() as session:
        assert session["mfa_verified"] is True

    client.post("/logout")
    login(client, email)
    replayed = client.post("/security/mfa/challenge", data={"code": code})
    assert replayed.status_code == 200
    assert b"already used" in replayed.data


def test_role_demotion_clears_mfa_elevation_before_later_promotion(monkeypatch):
    monkeypatch.setattr(rescueiq, "ADMIN_MFA_REQUIRED", True)
    email = "mfa-role-demotion@example.test"
    user_id = create_admin(email)
    with rescueiq.connect() as db:
        db.execute("UPDATE users SET totp_secret=?, totp_enabled=1 WHERE id=?", (rescueiq._protect_totp_secret(pyotp.random_base32()), user_id))
    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session.update(user_id=user_id, name="MFA Test Admin", role="admin", mfa_verified=True)

    with rescueiq.connect() as db:
        db.execute("UPDATE users SET role='user' WHERE id=?", (user_id,))
    demoted = client.get("/dashboard")
    assert demoted.status_code == 302
    with client.session_transaction() as session:
        assert "mfa_verified" not in session

    with rescueiq.connect() as db:
        db.execute("UPDATE users SET role='admin' WHERE id=?", (user_id,))
    promoted = client.get("/dashboard")
    assert promoted.status_code == 302
    assert promoted.headers["Location"].endswith("/security/mfa/challenge")


def test_password_reset_invalidates_pending_admin_mfa_login(monkeypatch):
    monkeypatch.setattr(rescueiq, "ADMIN_MFA_REQUIRED", True)
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    email = "mfa-pending-reset@example.test"
    user_id = create_admin(email)
    with rescueiq.connect() as db:
        db.execute(
            "UPDATE users SET totp_secret=?, totp_enabled=1 WHERE id=?",
            (rescueiq._protect_totp_secret(pyotp.random_base32()), user_id),
        )
    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session.update(
            mfa_pending_user_id=user_id,
            mfa_pending_session_version=0,
            mfa_pending_kind="challenge",
        )
    with rescueiq.connect() as db:
        db.execute("UPDATE users SET session_version=1 WHERE id=?", (user_id,))
    response = client.get("/security/mfa/challenge")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    with client.session_transaction() as session:
        assert "mfa_pending_user_id" not in session
