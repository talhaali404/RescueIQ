import base64
import hashlib
import hmac
import json

import pytest

import realtime_gateway as gateway


def make_ticket(secret, claims):
    claims = {**claims, "jti": claims.get("jti", "ticket-identifier-123456789")}
    raw = json.dumps(claims, separators=(",", ":"), sort_keys=True).encode()
    encoded = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    signature = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).digest()
    return encoded + "." + base64.urlsafe_b64encode(signature).rstrip(b"=").decode()


def test_ticket_accepts_scoped_unexpired_claims(monkeypatch):
    secret = "x" * 48
    monkeypatch.setenv("RESCUEIQ_REALTIME_TICKET_SECRET", secret)
    monkeypatch.setattr(gateway.time, "time", lambda: 1000)
    ticket = make_ticket(secret, {"sub": 7, "conversations": [12, 13], "exp": 1050})
    assert gateway._verify_ticket(ticket) == {"sub": 7, "conversations": [12, 13], "exp": 1050}


@pytest.mark.parametrize("claims", [
    {"sub": 7, "conversations": [12], "exp": 1000},
    {"sub": 7, "conversations": [12], "exp": 1066},
    {"sub": 7, "conversations": [], "exp": 1050},
    {"sub": 7, "conversations": [12, 12], "exp": 1050},
    {"sub": True, "conversations": [12], "exp": 1050},
    {"sub": 7, "conversations": ["12"], "exp": 1050},
])
def test_ticket_rejects_expired_or_invalid_claims(monkeypatch, claims):
    secret = "x" * 48
    monkeypatch.setenv("RESCUEIQ_REALTIME_TICKET_SECRET", secret)
    monkeypatch.setattr(gateway.time, "time", lambda: 1000)
    with pytest.raises(ValueError):
        gateway._verify_ticket(make_ticket(secret, claims))


def test_ticket_rejects_tampering_and_missing_secret(monkeypatch):
    secret = "x" * 48
    monkeypatch.setenv("RESCUEIQ_REALTIME_TICKET_SECRET", secret)
    monkeypatch.setattr(gateway.time, "time", lambda: 1000)
    ticket = make_ticket(secret, {"sub": 7, "conversations": [12], "exp": 1050})
    with pytest.raises(ValueError):
        gateway._verify_ticket(ticket + "x")
    monkeypatch.setenv("RESCUEIQ_REALTIME_TICKET_SECRET", "short")
    with pytest.raises(ValueError):
        gateway._verify_ticket(ticket)


def test_gateway_origin_requires_exact_https_allowlist(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", "https://rescueiq.vercel.app,https://command.rescueiq.org")
    assert gateway._origin_allowed("https://rescueiq.vercel.app")
    assert not gateway._origin_allowed("http://rescueiq.vercel.app")
    assert not gateway._origin_allowed("https://evil.example")
    assert not gateway._origin_allowed(None)


def test_ticket_requires_nonce_identifier(monkeypatch):
    secret = "x" * 48
    monkeypatch.setenv("RESCUEIQ_REALTIME_TICKET_SECRET", secret)
    monkeypatch.setattr(gateway.time, "time", lambda: 1000)
    ticket = make_ticket(secret, {"sub": 7, "conversations": [12], "exp": 1050, "jti": "short"})
    with pytest.raises(ValueError):
        gateway._verify_ticket(ticket)
