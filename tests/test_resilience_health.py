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
    assert ready_recovered.get_json()["status"] == "ready"
    assert ready_recovered.get_json()["features"]["evidence_validation"] == "database_fallback"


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
    assert recovered.get_json()["status"] == "ready"
    assert recovered.get_json()["features"]["evidence_validation"] == "database_fallback"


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
    assert recovered.get_json()["status"] == "ready"
    assert recovered.get_json()["features"]["evidence_validation"] == "database_fallback"


def test_readiness_fails_when_butterfly_schema_is_incomplete(monkeypatch, tmp_path):
    import sqlite3

    partial_db = tmp_path / "partial-butterfly.db"
    with sqlite3.connect(partial_db) as db:
        db.execute("CREATE TABLE unrelated_table (id INTEGER PRIMARY KEY)")
    monkeypatch.setenv("RESCUEIQ_BUTTERFLY_DB_PATH", str(partial_db))

    response = rescueiq.app.test_client().get("/health/ready")
    assert response.status_code == 503
    assert response.get_json() == {"status": "not_ready"}



def test_worker_health_fails_until_worker_reports_and_when_heartbeat_is_stale(monkeypatch):
    from datetime import timedelta

    client = rescueiq.app.test_client()
    monkeypatch.setenv("RESCUEIQ_WORKER_STALE_SECONDS", "30")

    missing = client.get("/health/worker")
    assert missing.status_code == 503
    assert missing.get_json() == {"status": "worker_unhealthy"}

    with rescueiq.connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS worker_heartbeat (
                worker_name TEXT PRIMARY KEY,
                last_seen_at TEXT NOT NULL
            )
        """)
        db.execute(
            """INSERT INTO worker_heartbeat(worker_name, last_seen_at) VALUES (?, ?)
               ON CONFLICT(worker_name) DO UPDATE SET last_seen_at=excluded.last_seen_at""",
            ("escalation", rescueiq.utc_text()),
        )

    healthy = client.get("/health/worker")
    assert healthy.status_code == 200
    assert healthy.get_json() == {"status": "worker_healthy"}

    with rescueiq.connect() as db:
        db.execute(
            "UPDATE worker_heartbeat SET last_seen_at=? WHERE worker_name=?",
            (rescueiq.utc_text(rescueiq.utc_now() - timedelta(seconds=60)), "escalation"),
        )

    stale = client.get("/health/worker")
    assert stale.status_code == 503
    assert stale.get_json() == {"status": "worker_unhealthy"}



def test_worker_process_persists_heartbeat(monkeypatch):
    import worker

    monkeypatch.setattr(worker, "connect", rescueiq.connect)
    worker.record_worker_heartbeat()

    with rescueiq.connect() as db:
        row = db.execute(
            "SELECT last_seen_at FROM worker_heartbeat WHERE worker_name=?",
            ("escalation",),
        ).fetchone()

    assert row is not None
    assert rescueiq.datetime.fromisoformat(row["last_seen_at"]).tzinfo is None


def test_worker_health_invalid_stale_setting_fails_closed(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_WORKER_STALE_SECONDS", "not-a-number")
    response = rescueiq.app.test_client().get("/health/worker")
    assert response.status_code == 503
    assert response.get_json() == {"status": "worker_unhealthy"}
