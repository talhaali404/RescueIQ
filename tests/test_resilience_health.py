"""Readiness must fail closed during outages and recover after dependencies return."""
import app as rescueiq


def test_database_outage_keeps_liveness_up_but_readiness_down_and_recovers(monkeypatch):
    client = rescueiq.app.test_client()
    original_connect = rescueiq.connect

    def unavailable_database():
        raise OSError("simulated database outage")

    monkeypatch.setattr(rescueiq, "connect", unavailable_database)

    live = client.get("/health/live")
    ready_down = client.get("/health/ready")
    assert live.status_code == 200
    assert live.get_json() == {"status": "alive"}
    assert ready_down.status_code == 503
    assert ready_down.get_json() == {"status": "not_ready"}

    monkeypatch.setattr(rescueiq, "connect", original_connect)
    ready_recovered = client.get("/health/ready")
    assert ready_recovered.status_code == 200
    assert ready_recovered.get_json() == {"status": "ready"}


def test_redis_outage_marks_readiness_down_then_recovers(monkeypatch):
    client = rescueiq.app.test_client()

    class RedisProbe:
        def __init__(self):
            self.available = False

        def ping(self):
            if not self.available:
                raise OSError("simulated Redis outage")
            return True

    probe = RedisProbe()
    monkeypatch.setattr(rescueiq, "rate_limit_redis", probe)

    unavailable = client.get("/health/ready")
    assert unavailable.status_code == 503
    assert unavailable.get_json() == {"status": "not_ready"}

    probe.available = True
    recovered = client.get("/health/ready")
    assert recovered.status_code == 200
    assert recovered.get_json() == {"status": "ready"}
