import uuid

import app as rescueiq


def _session(client, user_id, role, name):
    with client.session_transaction() as state:
        state["user_id"] = user_id
        state["role"] = role
        state["name"] = name


def _create_user():
    email = f"network-{uuid.uuid4().hex[:12]}@example.test"
    with rescueiq.connect() as db:
        row = db.execute("""
            INSERT INTO users(name, email, password, role)
            VALUES (?, ?, ?, 'user') RETURNING id
        """, ("Network Test User", email, "test-password-hash")).fetchone()
    return row[0]


def test_organization_registration_requires_review_and_admin_can_approve(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")

    created = client.post("/api/network/organizations", json={
        "name": "Test Regional Rescue",
        "organization_type": "RESCUE_SERVICE",
        "province": "Sindh",
        "district": "Hyderabad",
        "contact_email": "ops@example.test",
        "registration_number": "TEST-001",
    })
    assert created.status_code == 201
    organization_id = created.get_json()["organization_id"]
    assert created.get_json()["status"] == "PENDING"

    pending = client.get("/api/network/organizations")
    assert pending.status_code == 200
    assert pending.get_json()["organizations"][0]["status"] == "PENDING"

    admin = rescueiq.app.test_client()
    _session(admin, 1, "admin", "Test Admin")
    review = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "APPROVE", "note": "Verification completed for test."},
    )
    assert review.status_code == 200
    assert review.get_json()["status"] == "ACTIVE"

    staff_id = _create_user()
    with rescueiq.connect() as db:
        staff_email = db.execute("SELECT email FROM users WHERE id=?", (staff_id,)).fetchone()["email"]
    member = client.post(
        f"/api/network/organizations/{organization_id}/members",
        json={"email": staff_email, "member_role": "DRIVER"},
    )
    assert member.status_code == 201
    assert member.get_json()["member_role"] == "DRIVER"

    units = client.post(
        f"/api/network/organizations/{organization_id}/units",
        json={"unit_name": "Test Ambulance 01", "unit_type": "AMBULANCE"},
    )
    assert units.status_code == 201
    unit_id = units.get_json()["unit_id"]

    driver = rescueiq.app.test_client()
    _session(driver, staff_id, "user", "Network Test User")
    location = driver.post(
        f"/api/network/units/{unit_id}/location",
        json={"latitude": 25.3960, "longitude": 68.3578, "accuracy": 12},
    )
    assert location.status_code == 200
    assert location.get_json()["availability"] == "AVAILABLE"

    with rescueiq.connect() as db:
        incident = db.execute("""
            INSERT INTO incidents(
                title, description, category, severity, priority, location,
                status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?) RETURNING id
        """, ("Network test incident", "Test incident for organization dispatch.",
              "Medical", "High", 78, "Hyderabad", "2026-12-30 10:00")).fetchone()
    incident_id = incident[0]

    offered = admin.post(
        f"/api/network/incidents/{incident_id}/dispatch-offers",
        json={"organization_ids": [organization_id], "message": "Please review availability."},
    )
    assert offered.status_code == 201
    request_id = offered.get_json()["created_request_ids"][0]

    received = client.get(f"/api/network/dispatch-requests?organization_id={organization_id}")
    assert received.status_code == 200
    assert received.get_json()["dispatch_requests"][0]["status"] == "PENDING"

    accepted = client.post(
        f"/api/network/dispatch-requests/{request_id}/decision",
        json={"decision": "ACCEPT", "note": "Unit available for dispatcher coordination."},
    )
    assert accepted.status_code == 200
    assert accepted.get_json()["status"] == "ACCEPTED"

    conversation = admin.post(
        f"/api/network/incidents/{incident_id}/conversations",
        json={"organization_id": organization_id},
    )
    assert conversation.status_code == 201
    conversation_id = conversation.get_json()["conversation_id"]

    sent = client.post(
        f"/api/network/conversations/{conversation_id}/messages",
        json={"message": "We are ready to coordinate with the command center."},
    )
    assert sent.status_code == 201

    messages = admin.get(f"/api/network/conversations/{conversation_id}/messages")
    assert messages.status_code == 200
    assert messages.get_json()["messages"][0]["message_text"] == (
        "We are ready to coordinate with the command center."
    )


def test_organization_network_rejects_invalid_gps_and_unverified_units(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")

    invalid = client.post("/api/network/units/999999/location", json={
        "latitude": 250, "longitude": 68,
    })
    assert invalid.status_code == 400

    not_allowed = client.post("/api/network/organizations/999999/units", json={
        "unit_name": "Unverified Unit", "unit_type": "AMBULANCE",
    })
    assert not_allowed.status_code == 403


def test_organization_network_requires_authentication():
    response = rescueiq.app.test_client().get("/api/network/organizations")
    assert response.status_code in (302, 401)


def test_network_portal_template_compiles():
    template = rescueiq.app.jinja_env.get_template("network.html")
    assert template is not None


def test_organization_network_schema_is_additive():
    with rescueiq.connect() as db:
        tables = {
            row["name"] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert {
        "organizations", "organization_members", "organization_units",
        "dispatch_requests", "vehicle_location_history",
        "network_conversations", "network_messages",
    }.issubset(tables)
