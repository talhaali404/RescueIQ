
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


def test_explicit_road_accident_keeps_road_accident_category_when_injuries_are_mentioned():
    category, severity, score, reason = rescueiq.analyze_incident(
        "Multi-vehicle road accident with injured people"
    )

    assert category == "Road Accident"
    assert severity == "High"
    assert score == 78
    assert reason


def test_admin_can_correct_incident_dispatch_category(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["role"] = "admin"
        session["name"] = "Test Admin"

    with rescueiq.connect() as db:
        incident_id = db.execute("""
            INSERT INTO incidents(
                title, description, category, severity, priority, location,
                status, assigned_to, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING id
        """, (
            "Multi-Vehicle Road Accident", "Several vehicles collided.",
            "Medical", "High", 78, "Test location", "Resolved", None,
            "2026-12-29 15:34:46"
        )).fetchone()[0]

    response = client.post(f"/incident/{incident_id}/update", data={
        "category": "Road Accident",
        "status": "Resolved",
        "assigned_to": "",
    })

    assert response.status_code == 302
    with rescueiq.connect() as db:
        incident = db.execute(
            "SELECT category FROM incidents WHERE id=?", (incident_id,)
        ).fetchone()
    assert incident["category"] == "Road Accident"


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
        db.execute("""
            INSERT INTO response_teams(team_name, team_type, latitude, longitude, status)
            VALUES (?, ?, ?, ?, ?)
        """, ("Test Fire Brigade", "Fire Brigade", 25.3960, 68.3578, "Available"))
        team = rescueiq.find_nearest_available_team(
            db, 25.3960, 68.3578, "Fire"
        )

    assert team is not None
    assert team["team_type"] == "Fire Brigade"
    assert team["team_name"] == "Test Fire Brigade"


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
    assert ready.get_json()["status"] == "ready"
    assert ready.get_json()["features"]["evidence_validation"] == "database_fallback"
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


def test_admin_can_create_update_and_delete_response_team(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["role"] = "admin"
        session["name"] = "Test Admin"

    created = client.post("/admin/teams", data={
        "team_name": "Test Ambulance 99",
        "team_type": "Ambulance",
        "latitude": "25.3960",
        "longitude": "68.3578",
        "status": "Available",
    }, follow_redirects=True)
    assert created.status_code == 200
    assert b"Test Ambulance 99" in created.data

    with rescueiq.connect() as db:
        team = db.execute(
            "SELECT * FROM response_teams WHERE team_name=?",
            ("Test Ambulance 99",)
        ).fetchone()
    assert team is not None

    updated = client.post(f"/admin/teams/{team['id']}/update", data={
        "team_name": "Test Ambulance 100",
        "team_type": "Medical Unit",
        "latitude": "25.3970",
        "longitude": "68.3590",
        "status": "Offline",
    }, follow_redirects=True)
    assert updated.status_code == 200
    assert b"Test Ambulance 100" in updated.data

    with rescueiq.connect() as db:
        changed = db.execute(
            "SELECT * FROM response_teams WHERE id=?", (team["id"],)
        ).fetchone()
    assert changed["team_name"] == "Test Ambulance 100"
    assert changed["team_type"] == "Medical Unit"
    assert changed["status"] == "Offline"

    deleted = client.post(
        f"/admin/teams/{team['id']}/delete", follow_redirects=True
    )
    assert deleted.status_code == 200
    with rescueiq.connect() as db:
        assert db.execute(
            "SELECT id FROM response_teams WHERE id=?", (team["id"],)
        ).fetchone() is None


def test_response_team_delete_is_blocked_while_active(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["role"] = "admin"
        session["name"] = "Test Admin"

    with rescueiq.connect() as db:
        db.execute("""
            INSERT INTO response_teams(team_name, team_type, latitude, longitude, status)
            VALUES ('Response Team A', 'Medical Unit', 25.3960, 68.3578, 'Available')
        """)
        db.execute("""
            INSERT INTO incidents(
                title, description, category, severity, priority, location,
                status, assigned_to, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            "Active team protection test", "Test incident description",
            "Medical", "High", 78, "Test Location", "Assigned",
            "Response Team A", "2026-12-03 12:00"
        ))
        team = db.execute(
            "SELECT id FROM response_teams WHERE team_name=?",
            ("Response Team A",)
        ).fetchone()

    response = client.post(
        f"/admin/teams/{team['id']}/delete", follow_redirects=True
    )
    assert response.status_code == 200
    with rescueiq.connect() as db:
        assert db.execute(
            "SELECT id FROM response_teams WHERE id=?", (team["id"],)
        ).fetchone() is not None
        db.execute(
            "DELETE FROM incidents WHERE title=?",
            ("Active team protection test",)
        )


def test_notifications_are_private_to_the_signed_in_account(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    with rescueiq.connect() as db:
        db.execute("""
            INSERT OR IGNORE INTO users(name, email, password, role)
            VALUES ('Notification User', 'notify-user@example.test', 'hash', 'user')
        """)
        user = db.execute(
            "SELECT id FROM users WHERE email=?",
            ("notify-user@example.test",)
        ).fetchone()
        db.execute("""
            INSERT INTO notifications(
                user_id, incident_id, notification_type, title,
                message, is_read, created_at
            ) VALUES (?, NULL, 'test', 'Private update', 'Only for this user', 0, ?)
        """, (user["id"], "2026-12-03T12:00:00"))
        notification_id = db.execute(
            "SELECT id FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (user["id"],)
        ).fetchone()["id"]

    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["role"] = "admin"
        session["name"] = "Test Admin"
    hidden = client.get("/notifications")
    assert b"Private update" not in hidden.data
    client.post(f"/notifications/{notification_id}/read")
    with rescueiq.connect() as db:
        row = db.execute(
            "SELECT is_read FROM notifications WHERE id=?", (notification_id,)
        ).fetchone()
    assert row["is_read"] == 0

    with client.session_transaction() as session:
        session["user_id"] = user["id"]
        session["role"] = "user"
        session["name"] = "Notification User"
    visible = client.get("/notifications")
    assert b"Private update" in visible.data
    unread_before = client.get("/api/notifications").get_json()
    assert unread_before["unread_count"] == 1
    mark_response = client.post(
        f"/notifications/{notification_id}/read", follow_redirects=False
    )
    assert mark_response.status_code == 302
    assert mark_response.headers["Location"].endswith("/notifications")
    with rescueiq.connect() as db:
        row = db.execute(
            "SELECT is_read FROM notifications WHERE id=?", (notification_id,)
        ).fetchone()
    assert row["is_read"] == 1
    unread_after = client.get("/api/notifications").get_json()
    assert unread_after["unread_count"] == 0


def test_notification_delete_is_account_scoped(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    with rescueiq.connect() as db:
        db.execute("""
            INSERT OR IGNORE INTO users(name, email, password, role)
            VALUES ('Delete Test User', 'delete-notify@example.test', 'hash', 'user')
        """)
        user = db.execute(
            "SELECT id FROM users WHERE email=?",
            ("delete-notify@example.test",)
        ).fetchone()
        db.execute("""
            INSERT INTO notifications(
                user_id, notification_type, title, message, is_read, created_at
            ) VALUES (?, 'test', 'Delete me', 'Scoped record', 0, ?)
        """, (user["id"], "2026-12-03T15:00:00"))
        notification_id = db.execute(
            "SELECT id FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 1",
            (user["id"],)
        ).fetchone()["id"]

    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["role"] = "admin"
        session["name"] = "Test Admin"
    client.post(f"/notifications/{notification_id}/delete")
    with rescueiq.connect() as db:
        assert db.execute(
            "SELECT id FROM notifications WHERE id=?", (notification_id,)
        ).fetchone() is not None

    with client.session_transaction() as session:
        session["user_id"] = user["id"]
        session["role"] = "user"
        session["name"] = "Delete Test User"
    response = client.post(
        f"/notifications/{notification_id}/delete", follow_redirects=False
    )
    assert response.status_code == 302
    with rescueiq.connect() as db:
        assert db.execute(
            "SELECT id FROM notifications WHERE id=?", (notification_id,)
        ).fetchone() is None


def test_profile_requires_current_password_for_password_change(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["role"] = "admin"
        session["name"] = "Test Admin"
    response = client.post("/profile", data={
        "name": "Updated Admin",
        "current_password": "wrong-password",
        "new_password": "A-secure-new-password",
        "confirm_password": "A-secure-new-password",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Current password is incorrect" in response.data


def test_admin_analytics_and_csv_export(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["role"] = "admin"
        session["name"] = "Test Admin"
    page = client.get("/admin/analytics")
    assert page.status_code == 200
    assert b"analytics." in page.data
    exported = client.get("/admin/reports.csv")
    assert exported.status_code == 200
    assert exported.mimetype == "text/csv"
    assert b"Incident ID,Title,Category" in exported.data


def test_user_profile_is_account_scoped(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["role"] = "admin"
        session["name"] = "Test Admin"
    response = client.get("/profile")
    assert response.status_code == 200
    assert b"Account settings" in response.data

def test_emergency_relevance_gate_accepts_supported_emergency_reports():
    examples = [
        ("Building mein aag lag gai hai", "Fire in building"),
        ("A person is unconscious and not breathing", "Medical emergency"),
        ("Road par accident hua hai aur log zakhmi hain", "Road accident"),
        ("Ghar mein flood ka pani bhar raha hai", "Flood"),
        ("Someone is threatening people with a weapon", "Security threat"),
        ("People trapped after building collapsed", "Rescue needed"),
    ]
    for description, title in examples:
        assert rescueiq.is_emergency_related(description, title)


def test_emergency_relevance_gate_rejects_unrelated_or_gibberish_text():
    examples = [
        ("Mujhe yeh movie pasand hai", "Movie"),
        ("abcdefg", "Random"),
        ("What is your favourite football team?", "Question"),
        ("Today is a beautiful sunny day", "Weather"),
    ]
    for description, title in examples:
        assert not rescueiq.is_emergency_related(description, title)




def test_authenticated_csrf_token_endpoint_and_api_error_are_json(monkeypatch):
    client = rescueiq.app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = 1
        session["role"] = "admin"
        session["name"] = "Test Admin"

    # API requests without a token must remain protected and return JSON,
    # rather than an HTML error page that breaks fetch().json() callers.
    missing = client.post(
        "/api/ai/assist",
        json={"feature": "dispatch", "context": "Test dispatch context"},
    )
    assert missing.status_code == 400
    assert missing.is_json
    assert missing.get_json()["code"] == "csrf_failed"

    token_response = client.get("/api/csrf-token")
    assert token_response.status_code == 200
    assert token_response.is_json
    assert token_response.headers["Cache-Control"] == "no-store, max-age=0"
    token = token_response.get_json()["csrf_token"]
    assert token

    # A fresh token should pass CSRF validation. The AI consent guard then
    # returns 403 in the test account, proving the request reached the view.
    accepted = client.post(
        "/api/ai/assist",
        json={"feature": "dispatch", "context": "Test dispatch context"},
        headers={"X-CSRFToken": token},
    )
    assert accepted.status_code == 403
    assert accepted.get_json()["success"] is False
    assert "consent" in accepted.get_json()["message"].lower()
