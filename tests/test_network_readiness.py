import pytest

import scripts.check_network_readiness as readiness


class _ReadyRedis:
    def ping(self):
        return True

    def close(self):
        pass


@pytest.fixture
def realtime_environment(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_REALTIME_REDIS_URL", "rediss://redis.example")
    monkeypatch.setenv("RESCUEIQ_REALTIME_TICKET_SECRET", "s" * 48)
    monkeypatch.setenv("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", "https://rescueiq.example")
    monkeypatch.setattr(
        readiness.redis.Redis,
        "from_url",
        lambda *_args, **_kwargs: _ReadyRedis(),
    )


def test_realtime_preflight_accepts_canonical_gateway_url(monkeypatch, realtime_environment):
    monkeypatch.setenv("RESCUEIQ_REALTIME_WS_URL", "wss://gateway.example/ws")
    ok, detail = readiness.check_realtime()
    assert ok is True
    assert "Shared Redis reachable" in detail


@pytest.mark.parametrize("gateway_url", [
    "wss://gateway.example/ws/",
    "wss://gateway.example/ws?",
    "wss://gateway.example/ws#",
    "wss://gateway.example/ws?token=secret",
    "wss://user@gateway.example/ws",
    "ws://gateway.example/ws",
    "wss://gateway.example/other",
])
def test_realtime_preflight_rejects_noncanonical_gateway_urls(
    monkeypatch, realtime_environment, gateway_url
):
    monkeypatch.setenv("RESCUEIQ_REALTIME_WS_URL", gateway_url)
    ok, detail = readiness.check_realtime()
    assert ok is False
    assert "WebSocket gateway URL" in detail


@pytest.mark.parametrize("origin", [
    "https://rescueiq.example/",
    "https://rescueiq.example?",
    "https://rescueiq.example#",
    "https://rescueiq.example/path",
    "https://user@rescueiq.example",
    "http://rescueiq.example",
])
def test_realtime_preflight_rejects_noncanonical_allowed_origins(
    monkeypatch, realtime_environment, origin
):
    monkeypatch.setenv("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", origin)
    monkeypatch.setenv("RESCUEIQ_REALTIME_WS_URL", "wss://gateway.example/ws")
    ok, detail = readiness.check_realtime()
    assert ok is False
    assert "Allowed origins" in detail
