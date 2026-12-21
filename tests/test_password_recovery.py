import hashlib
import os
from urllib.parse import urlparse

import pytest
from werkzeug.security import check_password_hash, generate_password_hash

import app as rescueiq


@pytest.fixture(autouse=True)
def reset_rate_limits():
    rescueiq.limiter.reset()
    yield
    rescueiq.limiter.reset()


def create_user(email):
    with rescueiq.connect() as db:
        db.execute(
            "INSERT INTO users(name, email, password, role) VALUES (?, ?, ?, 'user')",
            ("Password Recovery Test", email, generate_password_hash("Old-Password-123!")),
        )
        return db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()["id"]


def configure_mail(monkeypatch, sender):
    monkeypatch.setattr(rescueiq, "PASSWORD_RESET_EMAIL_CONFIGURED", True)
    monkeypatch.setattr(rescueiq, "PUBLIC_BASE_URL", "https://rescueiq.example.test")
    monkeypatch.setattr(rescueiq, "_send_password_reset_email", sender)
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)


def test_password_reset_is_hashed_expiring_single_use_and_revokes_sessions(monkeypatch):
    email = "password-reset-happy@example.test"
    user_id = create_user(email)
    sent = []
    configure_mail(monkeypatch, lambda recipient, link: sent.append((recipient, link)) or True)
    client = rescueiq.app.test_client()

    response = client.post("/forgot-password", data={"email": email})
    assert response.status_code == 302
    assert len(sent) == 1
    assert sent[0][0] == email
    raw_token = urlparse(sent[0][1]).path.rsplit("/", 1)[-1]
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()

    with rescueiq.connect() as db:
        stored = db.execute(
            "SELECT token_hash, expires_at, used_at FROM password_reset_tokens WHERE user_id=?",
            (user_id,),
        ).fetchone()
        assert stored["token_hash"] == token_hash
        assert raw_token not in stored["token_hash"]
        assert stored["used_at"] is None

    old_client = rescueiq.app.test_client()
    with old_client.session_transaction() as session:
        session.update(user_id=user_id, role="user", name="Old Session", session_version=0)

    reset_page = client.get(f"/reset-password/{raw_token}")
    assert reset_page.status_code == 200
    assert reset_page.headers["Cache-Control"] == "no-store, max-age=0"
    assert reset_page.headers["Referrer-Policy"] == "no-referrer"
    completed = client.post(f"/reset-password/{raw_token}", data={
        "password": "Brand-New-Strong-Password-456!",
        "confirm_password": "Brand-New-Strong-Password-456!",
    })
    assert completed.status_code == 302
    assert completed.headers["Location"].endswith("/login")

    with rescueiq.connect() as db:
        user = db.execute(
            "SELECT password, session_version FROM users WHERE id=?", (user_id,)
        ).fetchone()
        token = db.execute(
            "SELECT used_at FROM password_reset_tokens WHERE user_id=?", (user_id,)
        ).fetchone()
        event = db.execute(
            "SELECT action FROM audit_events WHERE entity_id=? AND action='security.password_reset'",
            (user_id,),
        ).fetchone()
    assert check_password_hash(user["password"], "Brand-New-Strong-Password-456!")
    assert user["session_version"] == 1
    assert token["used_at"] is not None
    assert event is not None

    old_session = old_client.get("/dashboard")
    assert old_session.status_code == 302
    assert old_session.headers["Location"].endswith("/login")
    replay = client.get(f"/reset-password/{raw_token}")
    assert replay.status_code == 400


def test_password_reset_request_is_generic_and_unknown_email_sends_nothing(monkeypatch):
    sent = []
    configure_mail(monkeypatch, lambda recipient, link: sent.append((recipient, link)) or True)
    client = rescueiq.app.test_client()
    response = client.post(
        "/forgot-password",
        data={"email": "not-registered@example.test"},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"If an account matches that email" in response.data
    assert sent == []


def test_password_reset_does_not_issue_tokens_without_mail_configuration(monkeypatch):
    monkeypatch.setattr(rescueiq, "PASSWORD_RESET_EMAIL_CONFIGURED", False)
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    user_id = create_user("password-reset-disabled@example.test")
    response = rescueiq.app.test_client().post(
        "/forgot-password", data={"email": "password-reset-disabled@example.test"}
    )
    assert response.status_code == 302
    with rescueiq.connect() as db:
        count = db.execute(
            "SELECT COUNT(*) FROM password_reset_tokens WHERE user_id=?", (user_id,)
        ).fetchone()[0]
    assert count == 0


def test_failed_email_delivery_invalidates_created_token(monkeypatch):
    user_id = create_user("password-reset-mail-fail@example.test")
    def fail_delivery(recipient, link):
        raise RuntimeError("simulated SMTP failure")
    configure_mail(monkeypatch, fail_delivery)
    response = rescueiq.app.test_client().post(
        "/forgot-password", data={"email": "password-reset-mail-fail@example.test"}
    )
    assert response.status_code == 302
    with rescueiq.connect() as db:
        token = db.execute(
            "SELECT used_at FROM password_reset_tokens WHERE user_id=?", (user_id,)
        ).fetchone()
    assert token is not None
    assert token["used_at"] is not None


def test_expired_password_reset_token_is_rejected(monkeypatch):
    user_id = create_user("password-reset-expired@example.test")
    raw_token = "expired-token-for-test-only"
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    with rescueiq.connect() as db:
        db.execute(
            "INSERT INTO password_reset_tokens(user_id, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (user_id, token_hash, "2000-01-01T00:00:00", rescueiq.utc_text()),
        )
    response = rescueiq.app.test_client().get(f"/reset-password/{raw_token}")
    assert response.status_code == 400
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_weak_or_mismatched_password_does_not_consume_reset_token(monkeypatch):
    user_id = create_user("password-reset-validation@example.test")
    raw_token = "valid-test-token-for-password-reset"
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    with rescueiq.connect() as db:
        db.execute(
            "INSERT INTO password_reset_tokens(user_id, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (user_id, token_hash, rescueiq.utc_text(rescueiq.utc_now() + rescueiq.timedelta(minutes=30)), rescueiq.utc_text()),
        )
    client = rescueiq.app.test_client()
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    weak = client.post(f"/reset-password/{raw_token}", data={
        "password": "short", "confirm_password": "short",
    })
    assert weak.status_code == 200
    mismatch = client.post(f"/reset-password/{raw_token}", data={
        "password": "Valid-Strong-Password-123!", "confirm_password": "Different-Password-456!",
    })
    assert mismatch.status_code == 200
    with rescueiq.connect() as db:
        token = db.execute(
            "SELECT used_at FROM password_reset_tokens WHERE token_hash=?", (token_hash,)
        ).fetchone()
    assert token["used_at"] is None


def test_new_reset_request_does_not_revoke_existing_link_and_account_cap_is_enforced(monkeypatch):
    email = "password-reset-cap@example.test"
    user_id = create_user(email)
    old_token_hash = hashlib.sha256(b"previous-valid-token").hexdigest()
    with rescueiq.connect() as db:
        db.execute(
            "INSERT INTO password_reset_tokens(user_id, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (user_id, old_token_hash, rescueiq.utc_text(rescueiq.utc_now() + rescueiq.timedelta(minutes=20)), rescueiq.utc_text()),
        )
    sent = []
    configure_mail(monkeypatch, lambda recipient, link: sent.append(link) or True)
    client = rescueiq.app.test_client()
    client.post("/forgot-password", data={"email": email})
    with rescueiq.connect() as db:
        old_token = db.execute(
            "SELECT used_at FROM password_reset_tokens WHERE token_hash=?", (old_token_hash,)
        ).fetchone()
        total = db.execute(
            "SELECT COUNT(*) FROM password_reset_tokens WHERE user_id=?", (user_id,)
        ).fetchone()[0]
    assert old_token["used_at"] is None
    assert total == 2
    assert len(sent) == 1

    with rescueiq.connect() as db:
        db.execute(
            "INSERT INTO password_reset_tokens(user_id, token_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (user_id, hashlib.sha256(b"third-token").hexdigest(), rescueiq.utc_text(rescueiq.utc_now() + rescueiq.timedelta(minutes=20)), rescueiq.utc_text()),
        )
    sent.clear()
    client.post("/forgot-password", data={"email": email})
    assert sent == []
    with rescueiq.connect() as db:
        count = db.execute(
            "SELECT COUNT(*) FROM password_reset_tokens WHERE user_id=?", (user_id,)
        ).fetchone()[0]
    assert count == 3
