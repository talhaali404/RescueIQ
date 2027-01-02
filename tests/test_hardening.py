import pytest

import alerts
import app as rescueiq
from app import app, limiter


@pytest.fixture
def client(monkeypatch):
    # monkeypatch restores these, so CSRF stays on for every other test.
    monkeypatch.setitem(app.config, "TESTING", True)
    monkeypatch.setitem(app.config, "WTF_CSRF_ENABLED", False)
    limiter.reset()
    yield app.test_client()
    limiter.reset()


def test_hundred_signups_from_one_ip_are_allowed(client, monkeypatch):
    monkeypatch.setattr(rescueiq, "SMTP_EMAIL_CONFIGURED", True)
    monkeypatch.setattr(rescueiq, "_send_signup_otp_email", lambda email, code: None)
    codes = [client.post("/register", data={
        "first_name": "Shared", "last_name": f"User{i}",
        "email": f"shared{i}@example.com",
        "password": "Password#123", "confirm_password": "Password#123",
    }).status_code for i in range(100)]
    assert codes == [302] * 100


def test_password_guessing_is_still_blocked(client):
    data = {"email": "victim@example.com", "password": "wrong-password"}
    codes = [client.post("/login", data=data).status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[5:] == [429, 429]


def test_alert_sent_once_per_problem(monkeypatch):
    sent = []
    monkeypatch.setenv("RESCUEIQ_ALERT_WEBHOOK_URL", "https://unused.invalid/webhook")
    monkeypatch.setattr(alerts, "_post", lambda url, body: sent.append(body) or True)
    alerts._last_sent.clear()
    assert alerts.send_alert("boom", key="k", wait=True)
    assert not alerts.send_alert("boom", key="k", wait=True)
    assert len(sent) == 1
