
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


def test_local_ml_classifier_is_available():
    assert rescueiq.ML_AVAILABLE is True
    assert rescueiq.classifier is not None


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
