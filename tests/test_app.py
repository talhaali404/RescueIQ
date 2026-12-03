
import os
import tempfile

# Give automated tests their own database.
os.environ["RESCUEIQ_DB_PATH"] = os.path.join(
    tempfile.gettempdir(),
    f"rescueiq_test_{os.getpid()}.db"
)

import app as rescueiq


def test_flask_application_exists():
    assert rescueiq.app is not None


def test_ai_classifies_incident():
    category, severity, score, reason = (
        rescueiq.analyze_incident(
            "A person is unconscious and not responding"
        )
    )

    assert category in [
        "Fire", "Road Accident", "Medical",
        "Security", "Flood", "Other"
    ]
    assert severity == "Critical"
    assert score == 95
    assert reason


def test_distance_calculation():
    distance = rescueiq.calculate_distance_km(
        25.3960, 68.3578,
        25.3960, 68.3578
    )

    assert distance == 0


def test_database_initialization():
    with rescueiq.connect() as db:
        tables = {
            row["name"]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

    assert "users" in tables
    assert "incidents" in tables
    assert "response_teams" in tables


def test_nearest_fire_team():
    with rescueiq.connect() as db:
        team = rescueiq.find_nearest_available_team(
            db, 25.3960, 68.3578, "Fire"
        )

    assert team is not None
    assert team["team_type"] == "Fire Brigade"


def test_invalid_category_has_no_team():
    with rescueiq.connect() as db:
        team = rescueiq.find_nearest_available_team(
            db, 25.3960, 68.3578, "Invalid Category"
        )

    assert team is None


def test_health_liveness_and_readiness_endpoints():
    client = rescueiq.app.test_client()

    live = client.get("/health/live")
    assert live.status_code == 200
    assert live.get_json() == {"status": "alive"}
    assert live.headers["Cache-Control"] == "no-store, max-age=0"

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.get_json() == {"status": "ready"}
    assert ready.headers["Cache-Control"] == "no-store, max-age=0"


def test_health_readiness_returns_503_when_database_is_unavailable(monkeypatch):
    def unavailable_database():
        raise RuntimeError("simulated database outage")

    monkeypatch.setattr(rescueiq, "connect", unavailable_database)
    response = rescueiq.app.test_client().get("/health/ready")
    assert response.status_code == 503
    assert response.get_json() == {"status": "not_ready"}


def test_health_readiness_returns_503_when_rate_limit_storage_is_unavailable(monkeypatch):
    class UnavailableRedis:
        def ping(self):
            raise RuntimeError("simulated Redis outage")

    monkeypatch.setattr(rescueiq, "rate_limit_redis", UnavailableRedis())
    response = rescueiq.app.test_client().get("/health/ready")
    assert response.status_code == 503
    assert response.get_json() == {"status": "not_ready"}
