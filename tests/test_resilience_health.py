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


def test_readiness_fails_when_drone_simulation_database_is_missing(monkeypatch, tmp_path):
    import sqlite3

    missing_drone_db = tmp_path / "not-created-yet.db"
    monkeypatch.setenv("RESCUEIQ_DRONE_DB_PATH", str(missing_drone_db))
    client = rescueiq.app.test_client()

    unavailable = client.get("/health/ready")
    assert unavailable.status_code == 503
    assert unavailable.get_json() == {"status": "not_ready"}

    with sqlite3.connect(missing_drone_db) as db:
        db.executescript("""
            CREATE TABLE drone_missions (id INTEGER PRIMARY KEY);
            CREATE TABLE rescue_drones (id INTEGER PRIMARY KEY);
            CREATE TABLE simulated_victims (id INTEGER PRIMARY KEY);
        """)

    recovered = client.get("/health/ready")
    assert recovered.status_code == 200
    assert recovered.get_json() == {"status": "ready"}


def test_readiness_fails_when_butterfly_schema_is_incomplete(monkeypatch, tmp_path):
    import sqlite3

    partial_db = tmp_path / "partial-butterfly.db"
    with sqlite3.connect(partial_db) as db:
        db.execute("CREATE TABLE unrelated_table (id INTEGER PRIMARY KEY)")
    monkeypatch.setenv("RESCUEIQ_BUTTERFLY_DB_PATH", str(partial_db))

    response = rescueiq.app.test_client().get("/health/ready")
    assert response.status_code == 503
    assert response.get_json() == {"status": "not_ready"}
