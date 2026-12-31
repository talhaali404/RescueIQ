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
    assert gateway._verify_ticket(ticket) == {"sub": 7, "conversations": [12, 13], "exp": 1050, "jti": "ticket-identifier-123456789"}


@pytest.mark.parametrize("claims", [
    {"sub": 7, "conversations": [12], "exp": 1000},
    {"sub": 7, "conversations": [12], "exp": 1066},
    {"sub": 7, "conversations": [], "exp": 1050},
    {"sub": 7, "conversations": [12, 12], "exp": 1050},
    {"sub": True, "conversations": [12], "exp": 1050},
    {"sub": -1, "conversations": [12], "exp": 1050},
    {"sub": 9223372036854775808, "conversations": [12], "exp": 1050},
    {"sub": 7, "conversations": [9223372036854775808], "exp": 1050},
    {"sub": 7, "conversations": [12], "exp": 1050, "jti": "bad nonce! with spaces"},
    {"sub": 7, "conversations": [12], "exp": 1050, "unexpected": "claim"},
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
    with pytest.raises(ValueError):
        gateway._decode_part("%%%")
    with pytest.raises(ValueError):
        gateway._decode_part("A" * 9000)
    monkeypatch.setenv("RESCUEIQ_REALTIME_TICKET_SECRET", "short")
    with pytest.raises(ValueError):
        gateway._verify_ticket(ticket)


def test_gateway_origin_requires_exact_https_allowlist(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", "https://rescueiq.vercel.app,https://command.rescueiq.org")
    assert gateway._origin_allowed("https://rescueiq.vercel.app")
    assert not gateway._origin_allowed("http://rescueiq.vercel.app")
    assert not gateway._origin_allowed("https://evil.example")
    assert not gateway._origin_allowed(None)
    assert not gateway._origin_allowed("https://rescueiq.vercel.app.evil.example")
    assert not gateway._origin_allowed("https://rescueiq.vercel.app/path")
    assert not gateway._origin_allowed("https://rescueiq.vercel.app/")
    assert not gateway._origin_allowed("https://rescueiq.vercel.app?")
    assert not gateway._origin_allowed("https://rescueiq.vercel.app#")
    assert not gateway._origin_allowed("https://user@rescueiq.vercel.app")
    assert not gateway._origin_allowed("https://[invalid")
    assert not gateway._origin_allowed("https://rescueiq.vercel.app:99999")


def test_ticket_requires_nonce_identifier(monkeypatch):
    secret = "x" * 48
    monkeypatch.setenv("RESCUEIQ_REALTIME_TICKET_SECRET", secret)
    monkeypatch.setattr(gateway.time, "time", lambda: 1000)
    ticket = make_ticket(secret, {"sub": 7, "conversations": [12], "exp": 1050, "jti": "short"})
    with pytest.raises(ValueError):
        gateway._verify_ticket(ticket)



def test_connection_claim_uses_expiring_unique_leases(monkeypatch):
    class FakeRedis:
        def __init__(self):
            self.members = {}
            self.expiry = {}
        def eval(self, script, key_count, key, *args):
            connection_id, lease_ms, ttl_ms, maximum = args
            now_ms = 1_000_000
            expiry_ms = now_ms + int(lease_ms)
            self.members.setdefault(key, {})
            self.members[key] = {member: score for member, score in self.members[key].items() if score > int(now_ms)}
            self.members[key][connection_id] = int(expiry_ms)
            self.expiry[key] = int(ttl_ms)
            if len(self.members[key]) > int(maximum):
                self.members[key].pop(connection_id, None)
                return 0
            return len(self.members[key])
    client = FakeRedis()
    monkeypatch.setattr(gateway.time, "time", lambda: 1000)
    assert gateway._claim_connection(client, 9, "a" * 32)
    assert gateway._claim_connection(client, 9, "b" * 32)
    assert len(client.members["rescueiq:realtime:connections:9"]) == 2


def test_connection_refresh_fails_if_lease_was_removed(monkeypatch):
    class FakeRedis:
        def eval(self, script, key_count, key, connection_id, expiry_ms, ttl_ms):
            return 0
    assert not gateway._refresh_connection(FakeRedis(), 9, "a" * 32)


def test_connection_claim_rejects_over_limit_without_leaking_lease(monkeypatch):
    class FakeRedis:
        def __init__(self):
            self.members = {}
        def eval(self, script, key_count, key, *args):
            connection_id, lease_ms, ttl_ms, maximum = args
            now_ms = 1_000_000
            expiry_ms = now_ms + int(lease_ms)
            members = self.members.setdefault(key, {})
            members.update({member: score for member, score in list(members.items()) if score > int(now_ms)})
            members[connection_id] = int(expiry_ms)
            if len(members) > int(maximum):
                members.pop(connection_id, None)
                return 0
            return len(members)
    client = FakeRedis()
    monkeypatch.setattr(gateway.time, "time", lambda: 1000)
    for index in range(gateway.MAX_CONNECTIONS_PER_USER):
        assert gateway._claim_connection(client, 9, str(index))
    assert not gateway._claim_connection(client, 9, "overflow")
    assert "overflow" not in client.members["rescueiq:realtime:connections:9"]
    assert len(client.members["rescueiq:realtime:connections:9"]) == gateway.MAX_CONNECTIONS_PER_USER


def test_auth_frame_requires_exact_shape_and_bounded_ticket():
    assert gateway._parse_auth_frame(json.dumps({"type": "auth", "ticket": "signed"})) == "signed"
    for frame in (None, "not-json", "{}", json.dumps({"type": "subscribe", "ticket": "x"}),
                  json.dumps({"type": "auth", "ticket": ""}),
                  json.dumps({"type": "auth", "ticket": "x" * 4097}),
                  " " * 8193):
        with pytest.raises(ValueError):
            gateway._parse_auth_frame(frame)


def test_notification_parser_accepts_only_scoped_positive_integer_ids():
    allowed = [12, 13]
    assert gateway._parse_notification(json.dumps({"conversation_id": 12, "message_id": 88}), allowed) == {
        "conversation_id": 12, "message_id": 88
    }
    for payload in (
        {"conversation_id": 99, "message_id": 88},
        {"conversation_id": 12, "message_id": 0},
        {"conversation_id": True, "message_id": 88},
        {"conversation_id": 12, "message_id": "88"},
        {"conversation_id": 12, "message_id": 9223372036854775808},
        {"conversation_id": 9223372036854775808, "message_id": 88},
        [],
    ):
        assert gateway._parse_notification(json.dumps(payload), allowed) is None
    assert gateway._parse_notification("x" * 4097, allowed) is None
    assert gateway._parse_notification("not-json", allowed) is None



def test_readiness_reports_malformed_redis_url_as_unavailable(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_REALTIME_REDIS_URL", "redis://malformed")
    monkeypatch.setenv("RESCUEIQ_REALTIME_TICKET_SECRET", "x" * 48)
    monkeypatch.setenv("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", "https://rescueiq.vercel.app")

    def reject_url(*args, **kwargs):
        raise ValueError("malformed Redis URL")

    monkeypatch.setattr(gateway.redis.Redis, "from_url", reject_url)
    response = gateway.app.test_client().get("/health/ready")
    assert response.status_code == 503
    assert response.get_json() == {"status": "not_ready", "reason": "redis_unavailable"}



def test_websocket_closes_cleanly_when_redis_url_cannot_be_parsed(monkeypatch):
    secret = "x" * 48
    monkeypatch.setenv("RESCUEIQ_REALTIME_TICKET_SECRET", secret)
    monkeypatch.setenv("RESCUEIQ_REALTIME_REDIS_URL", "redis://malformed")
    monkeypatch.setenv("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", "https://rescueiq.vercel.app")
    claims = {
        "sub": 7,
        "conversations": [12],
        "exp": int(gateway.time.time()) + 30,
    }
    ticket = make_ticket(secret, claims)

    class FakeWebSocket:
        def __init__(self):
            self.closed = []
        def receive(self, timeout=None):
            return json.dumps({"type": "auth", "ticket": ticket})
        def close(self, reason=None):
            self.closed.append(reason)

    def reject_url(*args, **kwargs):
        raise ValueError("malformed Redis URL")

    monkeypatch.setattr(gateway.redis.Redis, "from_url", reject_url)
    ws = FakeWebSocket()
    with gateway.app.test_request_context("/ws", headers={"Origin": "https://rescueiq.vercel.app"}):
        gateway.notifications(ws)
    assert ws.closed == ["gateway connection ended"]


def test_connection_refresh_rejects_expired_lease(monkeypatch):
    class FakeRedis:
        def eval(self, script, key_count, key, connection_id, expiry_ms, ttl_ms):
            assert "redis.call('TIME')" in script and "ZSCORE" in script
            return 0

    monkeypatch.setattr(gateway.time, "time", lambda: 1000)
    assert not gateway._refresh_connection(FakeRedis(), 9, "expired-lease")
