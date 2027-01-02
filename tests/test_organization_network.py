import hashlib
import json
import io
import sqlite3
import tempfile
import uuid

from pypdf import PdfWriter
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from pathlib import Path

import app as rescueiq
import organization_network as network


def _minimal_pdf_bytes(title="RescueIQ test evidence"):
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.add_metadata({"/Title": title})
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


class _MemoryBody:
    def __init__(self, data):
        self.stream = io.BytesIO(data)

    def iter_chunks(self, chunk_size):
        while chunk := self.stream.read(chunk_size):
            yield chunk

    def read(self, size=-1):
        return self.stream.read(size)

    def close(self):
        self.stream.close()


class _MemoryEvidenceStore:
    def __init__(self):
        self.objects = {}
        self.metadata = {}
        self.last_put = None

    def put_object(self, **kwargs):
        self.last_put = kwargs
        key = (kwargs["Bucket"], kwargs["Key"])
        self.objects[key] = kwargs["Body"].read()
        self.metadata[key] = dict(kwargs.get("Metadata") or {})

    def get_object(self, Bucket, Key):
        key = (Bucket, Key)
        raw = self.objects[key]
        return {
            "Body": _MemoryBody(raw),
            "ContentLength": len(raw),
            "Metadata": self.metadata.get(key, {}),
        }

    def delete_object(self, Bucket, Key):
        self.objects.pop((Bucket, Key), None)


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


def test_organization_registration_requires_document_review_and_dispatcher_confirmation(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    evidence_store = _MemoryEvidenceStore()
    monkeypatch.setattr(network, "_evidence_store", lambda: ("supabase", "private-test-bucket", evidence_store))
    monkeypatch.setattr(network, "_scan_evidence", lambda stream, expected_sha256=None: {"verdict": "CLEAN", "provider": "test"})
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")

    created = client.post("/api/network/organizations", json={
        "name": "Test Regional Rescue",
        "organization_type": "RESCUE_SERVICE",
        "province": "Sindh",
        "district": "Hyderabad",
        "contact_email": "ops@example.test",
        "authorized_representative": "Test Authorized Representative",
        "representative_designation": "Director",
        "authorization_basis": "OWNER",
        "authorization_confirmed": True,
        "registration_number": "TEST-001",
    })
    assert created.status_code == 201, created.get_json()
    organization_id = created.get_json()["organization_id"]
    assert created.get_json()["status"] == "PENDING"

    admin = rescueiq.app.test_client()
    _session(admin, 1, "admin", "Test Admin")
    missing_document_approval = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "APPROVE"},
    )
    assert missing_document_approval.status_code == 409

    oversized = client.post(
        f"/api/network/organizations/{organization_id}/evidence",
        data={"document": (io.BytesIO(b"%PDF-1.7\n" + b"x" * network.MAX_EVIDENCE_BYTES), "large.pdf")},
        content_type="multipart/form-data",
    )
    assert oversized.status_code == 400

    upload = client.post(
        f"/api/network/organizations/{organization_id}/evidence",
        data={"document": (io.BytesIO(_minimal_pdf_bytes()), "license.pdf")},
        content_type="multipart/form-data",
    )
    assert upload.status_code == 201
    assert evidence_store.last_put["Bucket"] == "private-test-bucket"
    assert "ServerSideEncryption" not in evidence_store.last_put
    assert "ACL" not in evidence_store.last_put
    evidence_id = upload.get_json()["evidence_id"]
    evidence_metadata = client.get(
        f"/api/network/organizations/{organization_id}/evidence"
    )
    assert evidence_metadata.status_code == 200
    listed_evidence = evidence_metadata.get_json()["evidence"][0]
    assert listed_evidence["scan_status"] == "CLEAN"
    assert listed_evidence["scanned_at"]

    observed_rescan_state = []
    def inspect_rescan_state(stream, expected_sha256=None):
        with rescueiq.connect() as db:
            current_scan = db.execute(
                "SELECT scan_status, scanned_at FROM organization_evidence WHERE id=?",
                (evidence_id,),
            ).fetchone()
        observed_rescan_state.append((current_scan["scan_status"], current_scan["scanned_at"]))
        return {"verdict": "CLEAN", "provider": "test"}

    monkeypatch.setattr(network, "_scan_evidence", inspect_rescan_state)
    rescanned = admin.post(f"/api/network/admin/evidence/{evidence_id}/rescan", json={})
    assert rescanned.status_code == 200
    assert rescanned.get_json()["scan_status"] == "CLEAN"
    assert observed_rescan_state == [("UNKNOWN", None)]
    with rescueiq.connect() as db:
        scan_claim = db.execute(
            "SELECT scan_token FROM organization_evidence WHERE id=?", (evidence_id,)
        ).fetchone()
    assert scan_claim["scan_token"] is None
    monkeypatch.setattr(network, "_scan_evidence", lambda stream, expected_sha256=None: {"verdict": "CLEAN", "provider": "test"})

    pending = client.get("/api/network/organizations")
    assert pending.status_code == 200
    assert pending.get_json()["organizations"][0]["status"] == "PENDING"

    evidence_review = admin.post(
        f"/api/network/admin/evidence/{evidence_id}/review",
        json={"decision": "APPROVE", "note": "Document inspected in test."},
    )
    assert evidence_review.status_code == 200
    downloaded = admin.get(f"/api/network/evidence/{evidence_id}/download")
    assert downloaded.status_code == 200
    assert downloaded.data.startswith(b"%PDF-")
    assert downloaded.headers["X-Content-Type-Options"] == "nosniff"

    # Evidence IDs are not authorization tokens: a user with no active
    # membership in this organization must not retrieve another tenant's file.
    unrelated_user_id = _create_user()
    unrelated_client = rescueiq.app.test_client()
    _session(unrelated_client, unrelated_user_id, "user", "Unrelated Network User")
    cross_organization_download = unrelated_client.get(
        f"/api/network/evidence/{evidence_id}/download"
    )
    assert cross_organization_download.status_code == 404

    # Object metadata can remain unchanged even if stored bytes are altered.
    # Downloads must verify the actual content hash, not trust metadata alone.
    object_key = evidence_store.last_put["Key"]
    stored_key = ("private-test-bucket", object_key)
    original_object = evidence_store.objects[stored_key]
    evidence_store.objects[stored_key] = b"X" + original_object[1:]
    tampered_download = admin.get(f"/api/network/evidence/{evidence_id}/download")
    assert tampered_download.status_code == 423
    evidence_store.objects[stored_key] = original_object

    def unavailable_storage():
        raise network.EvidenceStorageUnavailable("test storage unavailable")

    monkeypatch.setattr(network, "_evidence_store", unavailable_storage)
    failed_rescan = admin.post(
        f"/api/network/admin/evidence/{evidence_id}/rescan", json={}
    )
    assert failed_rescan.status_code == 503
    with rescueiq.connect() as db:
        released_claim = db.execute("""
            SELECT scan_status, scan_token FROM organization_evidence WHERE id=?
        """, (evidence_id,)).fetchone()
    assert released_claim["scan_status"] == "UNKNOWN"
    assert released_claim["scan_token"] is None
    monkeypatch.setattr(
        network, "_evidence_store",
        lambda: ("s3", "private-test-bucket", evidence_store),
    )

    with rescueiq.connect() as db:
        db.execute(
            "UPDATE organization_evidence SET scan_status='QUARANTINED' WHERE id=?",
            (evidence_id,),
        )
    quarantined_activation = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "APPROVE"},
    )
    assert quarantined_activation.status_code == 409

    with rescueiq.connect() as db:
        db.execute(
            "UPDATE organization_evidence SET scan_status='CLEAN' WHERE id=?",
            (evidence_id,),
        )
    review = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "APPROVE", "note": "Verification completed for test."},
    )
    assert review.status_code == 200
    assert review.get_json()["status"] == "ACTIVE"

    suspended = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "SUSPEND", "note": "Test suspension."},
    )
    assert suspended.status_code == 200
    pending_staff_id = _create_user()
    with rescueiq.connect() as db:
        db.execute("""
            INSERT INTO organization_members(
                organization_id, user_id, member_role, status, created_at
            ) VALUES (?, ?, 'VIEWER', 'PENDING', ?)
        """, (organization_id, pending_staff_id, rescueiq.utc_text()))
        db.execute(
            "UPDATE organization_evidence SET scan_status='QUARANTINED' WHERE id=?",
            (evidence_id,),
        )
    unsafe_reactivation = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "REACTIVATE", "note": "Must require a clean rescan."},
    )
    assert unsafe_reactivation.status_code == 409
    with rescueiq.connect() as db:
        db.execute(
            "UPDATE organization_evidence SET scan_status='CLEAN' WHERE id=?",
            (evidence_id,),
        )
    safe_reactivation = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "REACTIVATE", "note": "Evidence is clean again."},
    )
    assert safe_reactivation.status_code == 200
    assert safe_reactivation.get_json()["status"] == "ACTIVE"
    with rescueiq.connect() as db:
        pending_member = db.execute("""
            SELECT status FROM organization_members
            WHERE organization_id=? AND user_id=?
        """, (organization_id, pending_staff_id)).fetchone()
    assert pending_member["status"] == "PENDING"

    staff_id = _create_user()
    with rescueiq.connect() as db:
        staff_email = db.execute("SELECT email FROM users WHERE id=?", (staff_id,)).fetchone()["email"]
    member = client.post(
        f"/api/network/organizations/{organization_id}/members",
        json={"email": staff_email, "member_role": "DRIVER"},
    )
    assert member.status_code == 201
    assert member.get_json()["member_role"] == "DRIVER"

    promoted = client.patch(
        f"/api/network/organizations/{organization_id}/members/{staff_id}",
        json={"member_role": "ADMIN"},
    )
    assert promoted.status_code == 200

    additional_id = _create_user()
    with rescueiq.connect() as db:
        additional_email = db.execute(
            "SELECT email FROM users WHERE id=?", (additional_id,)
        ).fetchone()["email"]
    staff = rescueiq.app.test_client()
    _session(staff, staff_id, "user", "Network Test Administrator")
    denied_admin_assignment = staff.post(
        f"/api/network/organizations/{organization_id}/members",
        json={"email": additional_email, "member_role": "ADMIN"},
    )
    assert denied_admin_assignment.status_code == 403
    with rescueiq.connect() as db:
        assert db.execute(
            "SELECT 1 FROM organization_members WHERE organization_id=? AND user_id=?",
            (organization_id, additional_id),
        ).fetchone() is None

    owner_added_admin = client.post(
        f"/api/network/organizations/{organization_id}/members",
        json={"email": additional_email, "member_role": "ADMIN"},
    )
    assert owner_added_admin.status_code == 201
    cannot_promote_or_demote_admin = staff.patch(
        f"/api/network/organizations/{organization_id}/members/{additional_id}",
        json={"member_role": "DRIVER"},
    )
    assert cannot_promote_or_demote_admin.status_code == 403
    cannot_revoke_admin = staff.delete(
        f"/api/network/organizations/{organization_id}/members/{additional_id}"
    )
    assert cannot_revoke_admin.status_code == 403

    cannot_manage_admin = staff.patch(
        f"/api/network/organizations/{organization_id}/members/{staff_id}",
        json={"member_role": "DRIVER"},
    )
    assert cannot_manage_admin.status_code == 403
    demoted = client.patch(
        f"/api/network/organizations/{organization_id}/members/{staff_id}",
        json={"member_role": "DRIVER"},
    )
    assert demoted.status_code == 200

    units = client.post(
        f"/api/network/organizations/{organization_id}/units",
        json={"unit_name": "Test Ambulance 01", "unit_type": "AMBULANCE"},
    )
    assert units.status_code == 201
    unit_id = units.get_json()["unit_id"]
    for invalid_gps in (
        {"latitude": True, "longitude": 68.3578},
        {"latitude": 25.3960, "longitude": False},
        {"latitude": 25.3960, "longitude": 68.3578, "accuracy": True},
    ):
        invalid_location = client.post(
            f"/api/network/units/{unit_id}/location", json=invalid_gps,
        )
        assert invalid_location.status_code == 400
    unavailable_without_location = client.post(
        f"/api/network/units/{unit_id}/availability", json={"availability": "AVAILABLE"}
    )
    assert unavailable_without_location.status_code == 409

    driver = rescueiq.app.test_client()
    _session(driver, staff_id, "user", "Network Test User")
    location = driver.post(
        f"/api/network/units/{unit_id}/location",
        json={"latitude": 25.3960, "longitude": 68.3578, "accuracy": 12},
    )
    assert location.status_code == 200
    assert location.get_json()["availability"] == "OFFLINE"
    available = client.post(
        f"/api/network/units/{unit_id}/availability",
        json={"availability": "AVAILABLE"},
    )
    assert available.status_code == 200
    eligible_units = admin.get(
        f"/api/network/admin/organizations/{organization_id}/units/available"
    )
    assert eligible_units.status_code == 200
    assert [unit["id"] for unit in eligible_units.get_json()["units"]] == [unit_id]

    with rescueiq.connect() as db:
        incident = db.execute("""
            INSERT INTO incidents(
                title, description, category, severity, priority, location,
                latitude, longitude, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?) RETURNING id
        """, ("Network test incident", "Test incident for organization dispatch.",
              "Medical", "High", 78, "Hyderabad", 25.40, 68.36, "2026-12-30 10:00")).fetchone()
    incident_id = incident[0]
    with rescueiq.connect() as db:
        closed_incident = db.execute("""
            INSERT INTO incidents(
                title, description, category, severity, priority, location,
                latitude, longitude, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Cancelled', ?) RETURNING id
        """, ("Closed network test incident", "Must not receive offers.",
              "Medical", "Low", 10, "Hyderabad", 25.40, 68.36,
              rescueiq.utc_text())).fetchone()
    closed_incident_id = closed_incident[0]

    with rescueiq.connect() as db:
        stale_incident = db.execute("""
            INSERT INTO incidents(
                title, description, category, severity, priority, location,
                latitude, longitude, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?) RETURNING id
        """, ("Stale dispatch test", "Offer must not be accepted after closure.",
              "Medical", "High", 70, "Hyderabad", 25.40, 68.36,
              rescueiq.utc_text())).fetchone()
    stale_incident_id = stale_incident[0]
    stale_offer = admin.post(
        f"/api/network/incidents/{stale_incident_id}/dispatch-offers",
        json={"organization_ids": [organization_id]},
    )
    assert stale_offer.status_code == 201
    stale_request_id = stale_offer.get_json()["created_request_ids"][0]
    with rescueiq.connect() as db:
        db.execute("UPDATE incidents SET status='Resolved' WHERE id=?", (stale_incident_id,))
    stale_decision = client.post(
        f"/api/network/dispatch-requests/{stale_request_id}/decision",
        json={"decision": "ACCEPT"},
    )
    assert stale_decision.status_code == 409

    closed_offer = admin.post(
        f"/api/network/incidents/{closed_incident_id}/dispatch-offers",
        json={"organization_ids": [organization_id]},
    )
    assert closed_offer.status_code == 404
    closed_conversation = admin.post(
        f"/api/network/incidents/{closed_incident_id}/conversations",
        json={"organization_id": organization_id},
    )
    assert closed_conversation.status_code == 404

    class _GraphHopperResponse:
        ok = True
        headers = {"Content-Type": "application/json; charset=utf-8"}

        def __init__(self):
            self.raw = io.BytesIO(b'{"paths":[{"distance":4100.5,"time":360000}]}')

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.raw.close()

    def graphhopper_get(url, params, headers, timeout, allow_redirects, stream):
        assert url == "https://graphhopper.com/api/1/route"
        assert dict(params)["profile"] == "car"
        assert headers["Accept"] == "application/json"
        assert headers["Accept-Encoding"] == "identity"
        assert timeout == (3, 8)
        assert allow_redirects is False
        assert stream is True
        return _GraphHopperResponse()

    monkeypatch.setenv("RESCUEIQ_GRAPHHOPPER_API_KEY", "test-only-key")
    monkeypatch.setattr(network.requests, "get", graphhopper_get)
    route = admin.get(
        f"/api/network/routes/estimate?incident_id={incident_id}&unit_id={unit_id}"
    )
    assert route.status_code == 200
    assert route.get_json()["distance_meters"] == 4100.5
    assert route.get_json()["duration_seconds"] == 360
    assert route.get_json()["traffic_aware"] is False
    oversized_route_id = admin.get(
        "/api/network/routes/estimate?incident_id=9223372036854775808&unit_id=1"
    )
    assert oversized_route_id.status_code == 400

    offered = admin.post(
        f"/api/network/incidents/{incident_id}/dispatch-offers",
        json={"organization_ids": [organization_id], "message": "Please review availability."},
    )
    assert offered.status_code == 201
    request_id = offered.get_json()["created_request_ids"][0]

    received = client.get(f"/api/network/dispatch-requests?organization_id={organization_id}")
    assert received.status_code == 200
    assert received.get_json()["dispatch_requests"][0]["status"] == "PENDING"

    # The filtered total must count all matching offers, not just one page.
    # Dispatch requests are unique per incident/organization, so use two
    # separate incidents rather than inserting duplicate offers for one incident.
    with rescueiq.connect() as db:
        for index in range(2):
            followup_incident = db.execute("""
                INSERT INTO incidents(
                    title, description, category, severity, priority, location,
                    latitude, longitude, status, created_at
                ) VALUES (?, ?, 'Medical', 'Low', 10, 'Hyderabad',
                          25.40, 68.36, 'Pending', ?) RETURNING id
            """, (f"Follow-up network incident {index}", "Pagination test incident.",
                  rescueiq.utc_text())).fetchone()
            db.execute("""
                INSERT INTO dispatch_requests(
                    incident_id, organization_id, requested_by, status, message, created_at
                ) VALUES (?, ?, ?, 'PENDING', ?, ?)
            """, (followup_incident[0], organization_id, user_id,
                  f"Please review follow-up {index}", rescueiq.utc_text()))

    filtered_inbox = client.get(
        f"/api/network/dispatch-requests?organization_id={organization_id}"
        "&q=Please%20review&status=PENDING&limit=1&offset=0"
    )
    assert filtered_inbox.status_code == 200
    assert len(filtered_inbox.get_json()["dispatch_requests"]) == 1
    assert filtered_inbox.get_json()["pagination"]["total_count"] == 3
    empty_inbox = client.get(
        f"/api/network/dispatch-requests?organization_id={organization_id}"
        "&q=does-not-match&status=ALL"
    )
    assert empty_inbox.status_code == 200
    assert empty_inbox.get_json()["pagination"]["total_count"] == 0
    assert empty_inbox.get_json()["dispatch_requests"] == []
    invalid_inbox_status = client.get(
        f"/api/network/dispatch-requests?organization_id={organization_id}&status=UNKNOWN"
    )
    assert invalid_inbox_status.status_code == 400
    unrelated_inbox = unrelated_client.get(
        f"/api/network/dispatch-requests?organization_id={organization_id}"
    )
    assert unrelated_inbox.status_code == 403

    # Active members with read-only roles must not see dispatch messages or
    # response notes; the UI and backend now share the same role boundary.
    viewer_id = _create_user()
    with rescueiq.connect() as db:
        db.execute(
            "INSERT INTO organization_members(organization_id, user_id, member_role, status, created_at) "
            "VALUES (?, ?, 'VIEWER', 'ACTIVE', ?)",
            (organization_id, viewer_id, rescueiq.utc_text()),
        )
    viewer = rescueiq.app.test_client()
    _session(viewer, viewer_id, "user", "Network Viewer")
    viewer_dispatch_access = viewer.get(
        f"/api/network/dispatch-requests?organization_id={organization_id}"
    )
    assert viewer_dispatch_access.status_code == 403

    oversized_organization_filter = client.get(
        "/api/network/dispatch-requests?organization_id=9223372036854775808"
    )
    assert oversized_organization_filter.status_code == 403

    accepted = client.post(
        f"/api/network/dispatch-requests/{request_id}/decision",
        json={"decision": "ACCEPT", "note": "Unit available for dispatcher coordination."},
    )
    assert accepted.status_code == 200
    assert accepted.get_json()["status"] == "ACCEPTED"

    suspended_before_confirmation = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "SUSPEND", "note": "Pause agency before assignment."},
    )
    assert suspended_before_confirmation.status_code == 200
    blocked_suspended_assignment = admin.post(
        f"/api/network/dispatch-requests/{request_id}/confirm", json={"unit_id": unit_id}
    )
    assert blocked_suspended_assignment.status_code == 409
    reactivated_before_confirmation = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "REACTIVATE", "note": "Agency verification remains current."},
    )
    assert reactivated_before_confirmation.status_code == 200

    fractional_unit_id = admin.post(
        f"/api/network/dispatch-requests/{request_id}/confirm", json={"unit_id": unit_id + 0.5}
    )
    assert fractional_unit_id.status_code == 400
    boolean_unit_id = admin.post(
        f"/api/network/dispatch-requests/{request_id}/confirm", json={"unit_id": True}
    )
    assert boolean_unit_id.status_code == 400

    # Suspension cancels outstanding offers and takes units offline. After
    # reactivation, a dispatcher must explicitly restore fresh unit telemetry,
    # make the unit available, and retry/re-accept the cancelled offer.
    retried_after_reactivation = admin.post(
        f"/api/network/dispatch-requests/{request_id}/retry", json={}
    )
    assert retried_after_reactivation.status_code == 200
    reaccepted_after_reactivation = client.post(
        f"/api/network/dispatch-requests/{request_id}/decision",
        json={"decision": "ACCEPT", "note": "Reconfirmed after organization reactivation."},
    )
    assert reaccepted_after_reactivation.status_code == 200
    refreshed_location = driver.post(
        f"/api/network/units/{unit_id}/location",
        json={"latitude": 25.3960, "longitude": 68.3578, "accuracy": 10},
    )
    assert refreshed_location.status_code == 200
    restored_availability = client.post(
        f"/api/network/units/{unit_id}/availability", json={"availability": "AVAILABLE"}
    )
    assert restored_availability.status_code == 200

    confirmed = admin.post(
        f"/api/network/dispatch-requests/{request_id}/confirm",
        json={"unit_id": unit_id, "note": "Dispatcher confirmed response unit."},
    )
    assert confirmed.status_code == 200
    assert confirmed.get_json()["status"] == "CONFIRMED"
    assert confirmed.get_json()["unit_id"] == unit_id
    repeated_confirmation = admin.post(
        f"/api/network/dispatch-requests/{request_id}/confirm", json={"unit_id": unit_id}
    )
    assert repeated_confirmation.status_code == 409
    with rescueiq.connect() as db:
        unit = db.execute("SELECT availability FROM organization_units WHERE id=?", (unit_id,)).fetchone()
        dispatch = db.execute("SELECT status, unit_id FROM dispatch_requests WHERE id=?", (request_id,)).fetchone()
    assert unit["availability"] == "BUSY"
    assert dispatch["status"] == "CONFIRMED" and dispatch["unit_id"] == unit_id
    cannot_release_busy = client.post(
        f"/api/network/units/{unit_id}/availability", json={"availability": "AVAILABLE"}
    )
    assert cannot_release_busy.status_code == 409
    cancelled = admin.post(
        f"/api/network/dispatch-requests/{request_id}/cancel",
        json={"note": "Test assignment released by command staff."},
    )
    assert cancelled.status_code == 200
    with rescueiq.connect() as db:
        released_unit = db.execute(
            "SELECT availability FROM organization_units WHERE id=?", (unit_id,)
        ).fetchone()
        cancelled_request = db.execute(
            "SELECT status FROM dispatch_requests WHERE id=?", (request_id,)
        ).fetchone()
    assert released_unit["availability"] == "OFFLINE"
    assert cancelled_request["status"] == "CANCELLED"

    for malformed_organization_id in (
        12.5, True, "12.5", 0, -1, "١٢", "9223372036854775808",
        9223372036854775808,
    ):
        malformed_conversation = admin.post(
            f"/api/network/incidents/{incident_id}/conversations",
            json={"organization_id": malformed_organization_id},
        )
        assert malformed_conversation.status_code == 400

    for malformed_organization_ids in (
        ["١٢"], ["9223372036854775808"], [9223372036854775808]
    ):
        malformed_offer = admin.post(
            f"/api/network/incidents/{incident_id}/dispatch-offers",
            json={"organization_ids": malformed_organization_ids},
        )
        assert malformed_offer.status_code == 400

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
    assert messages.get_json()["next_after_id"] == sent.get_json()["message_id"]
    assert messages.get_json()["has_more"] is False
    oversized_cursor = admin.get(
        f"/api/network/conversations/{conversation_id}/messages?after_id=9223372036854775808"
    )
    assert oversized_cursor.status_code == 400
    oversized_path_id = admin.get(
        "/api/network/conversations/9223372036854775808/messages"
    )
    assert oversized_path_id.status_code == 404

    read_endpoint = f"/api/network/conversations/{conversation_id}/read"
    marked_read = client.post(read_endpoint, json={
        "message_id": sent.get_json()["message_id"],
    })
    assert marked_read.status_code == 200
    assert marked_read.get_json()["last_read_message_id"] == sent.get_json()["message_id"]
    # A delayed/stale client must not move its read cursor backwards.
    stale_read = client.post(read_endpoint, json={"message_id": 0})
    assert stale_read.status_code == 200
    read_state = client.get(read_endpoint)
    assert read_state.status_code == 200
    assert read_state.get_json()["last_read_message_id"] == sent.get_json()["message_id"]
    invalid_read = client.post(read_endpoint, json={"message_id": 999999999})
    assert invalid_read.status_code == 400
    oversized_read = client.post(
        read_endpoint, json={"message_id": 9223372036854775808},
    )
    assert oversized_read.status_code == 400

    # Create a genuinely separate incident conversation. The database
    # intentionally enforces one conversation per incident/organization pair.
    with rescueiq.connect() as db:
        other_incident = db.execute("""
            INSERT INTO incidents(
                title, description, category, severity, priority, location,
                latitude, longitude, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?) RETURNING id
        """, ("Second network test incident", "Separate thread for read-cursor isolation.",
              "Medical", "Medium", 40, "Hyderabad", 25.41, 68.37,
              rescueiq.utc_text())).fetchone()
    second_conversation = admin.post(
        f"/api/network/incidents/{other_incident[0]}/conversations",
        json={"organization_id": organization_id},
    )
    assert second_conversation.status_code == 201
    outsider_message = admin.post(
        f"/api/network/conversations/{second_conversation.get_json()['conversation_id']}/messages",
        json={"message": "Separate incident thread"},
    )
    assert outsider_message.status_code == 201
    cross_conversation = client.post(read_endpoint, json={
        "message_id": outsider_message.get_json()["message_id"],
    })
    assert cross_conversation.status_code == 400

    outsider_id = _create_user()
    outsider = rescueiq.app.test_client()
    _session(outsider, outsider_id, "user", "Unrelated User")
    assert outsider.get(read_endpoint).status_code == 403
    assert outsider.post(read_endpoint, json={"message_id": 0}).status_code == 403

    revoked = client.delete(
        f"/api/network/organizations/{organization_id}/members/{staff_id}"
    )
    assert revoked.status_code == 200
    no_longer_member = driver.post(
        f"/api/network/units/{unit_id}/location",
        json={"latitude": 25.3961, "longitude": 68.3579, "accuracy": 12},
    )
    assert no_longer_member.status_code == 403

    with rescueiq.connect() as db:
        revoked_email = db.execute(
            "SELECT email FROM users WHERE id=?", (staff_id,)
        ).fetchone()["email"]
    reinstated = client.post(
        f"/api/network/organizations/{organization_id}/members",
        json={"email": revoked_email, "member_role": "VIEWER"},
    )
    assert reinstated.status_code == 201
    assert reinstated.get_json()["member_role"] == "VIEWER"
    with rescueiq.connect() as db:
        membership_rows = db.execute("""
            SELECT member_role, status FROM organization_members
            WHERE organization_id=? AND user_id=?
        """, (organization_id, staff_id)).fetchall()
    assert len(membership_rows) == 1
    assert membership_rows[0]["member_role"] == "VIEWER"
    assert membership_rows[0]["status"] == "ACTIVE"


def test_organization_registration_requires_universal_authorization(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")
    payload = {
        "name": "Authorization Test Organization",
        "organization_type": "NGO",
        "province": "Sindh",
        "district": "Hyderabad",
        "contact_email": "authorization@example.test",
    }
    missing = client.post("/api/network/organizations", json=payload)
    assert missing.status_code == 400
    assert "authorized representative" in missing.get_json()["error"].lower()

    payload.update({
        "authorized_representative": "Ayesha Test",
        "representative_designation": "Director",
        "authorization_basis": "BOARD_RESOLUTION",
        "authorization_confirmed": True,
    })
    created = client.post("/api/network/organizations", json=payload)
    assert created.status_code == 201
    with rescueiq.connect() as db:
        organization = db.execute("""
            SELECT authorized_representative, representative_designation,
                   authorization_basis, authorization_confirmed
            FROM organizations WHERE id=?
        """, (created.get_json()["organization_id"],)).fetchone()
    assert organization["authorized_representative"] == "Ayesha Test"
    assert organization["representative_designation"] == "Director"
    assert organization["authorization_basis"] == "BOARD_RESOLUTION"
    assert organization["authorization_confirmed"] == 1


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


def test_network_json_array_returns_validation_error_not_server_error(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")
    response = client.post("/api/network/organizations", json=["invalid", "shape"])
    assert response.status_code == 400


def test_evidence_upload_fails_closed_without_storage_and_rejects_unknown_file_type(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    for name in (
        "RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", "RESCUEIQ_EVIDENCE_S3_BUCKET",
        "RESCUEIQ_EVIDENCE_S3_REGION", "RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL",
        "RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID", "RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(network, "_scan_evidence", lambda stream, expected_sha256=None: {"verdict": "CLEAN", "provider": "test"})
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")
    created = client.post("/api/network/organizations", json={
        "name": "Storage configuration test",
        "organization_type": "NGO",
        "province": "Sindh",
        "district": "Hyderabad",
        "contact_email": "storage@example.test",
        "authorized_representative": "Test Authorized Representative",
        "representative_designation": "Director",
        "authorization_basis": "OWNER",
        "authorization_confirmed": True,
    })
    organization_id = created.get_json()["organization_id"]
    invalid = client.post(
        f"/api/network/organizations/{organization_id}/evidence",
        data={"document": (io.BytesIO(b"not a PDF"), "document.pdf")},
        content_type="multipart/form-data",
    )
    assert invalid.status_code == 400
    # Supabase Storage is optional for the university demo. With no S3
    # credentials, the bounded evidence bytes are stored in the existing DB.
    fallback_upload = client.post(
        f"/api/network/organizations/{organization_id}/evidence",
        data={"document": (io.BytesIO(_minimal_pdf_bytes("Database fallback test")), "document.pdf")},
        content_type="multipart/form-data",
    )
    assert fallback_upload.status_code == 201
    evidence_id = fallback_upload.get_json()["evidence_id"]
    with rescueiq.connect() as db:
        saved_evidence = db.execute(
            "SELECT object_key, content_bytes, sha256 FROM organization_evidence WHERE id=?",
            (evidence_id,),
        ).fetchone()
    assert saved_evidence["object_key"].startswith("database://")
    assert saved_evidence["content_bytes"]
    assert saved_evidence["sha256"]


def test_evidence_upload_fails_closed_when_malware_scanner_is_unavailable(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    monkeypatch.setattr(
        network, "_scan_evidence",
        lambda stream, expected_sha256=None: (_ for _ in ()).throw(network.EvidenceMalwareScanUnavailable("offline")),
    )
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")
    created = client.post("/api/network/organizations", json={
        "name": "Scanner unavailable test", "organization_type": "NGO",
        "province": "Sindh", "district": "Hyderabad",
        "contact_email": "scanner@example.test",
        "authorized_representative": "Test Authorized Representative",
        "representative_designation": "Director",
        "authorization_basis": "OWNER",
        "authorization_confirmed": True,
    })
    organization_id = created.get_json()["organization_id"]
    response = client.post(
        f"/api/network/organizations/{organization_id}/evidence",
        data={"document": (io.BytesIO(_minimal_pdf_bytes("Storage unavailable test")), "document.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 503
    assert "not stored" in response.get_json()["error"]


def test_evidence_upload_rejects_malware_scanner_findings(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    monkeypatch.setattr(network, "_scan_evidence", lambda stream, expected_sha256=None: "INFECTED")
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")
    created = client.post("/api/network/organizations", json={
        "name": "Scanner detection test", "organization_type": "NGO",
        "province": "Sindh", "district": "Hyderabad",
        "contact_email": "infected@example.test",
        "authorized_representative": "Test Authorized Representative",
        "representative_designation": "Director",
        "authorization_basis": "OWNER",
        "authorization_confirmed": True,
    })
    organization_id = created.get_json()["organization_id"]
    response = client.post(
        f"/api/network/organizations/{organization_id}/evidence",
        data={"document": (io.BytesIO(_minimal_pdf_bytes("Malware flagged test")), "document.pdf")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert "flagged" in response.get_json()["error"]


def test_unit_location_history_is_bounded_per_unit(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    user_id = _create_user()
    with rescueiq.connect() as db:
        organization = db.execute("""
            INSERT INTO organizations(name, organization_type, province, district,
                contact_email, status, created_by, created_at)
            VALUES ('History test', 'NGO', 'Sindh', 'Hyderabad', 'history@example.test',
                'ACTIVE', ?, ?) RETURNING id
        """, (user_id, rescueiq.utc_text())).fetchone()
        organization_id = organization[0]
        db.execute("""
            INSERT INTO organization_members(organization_id, user_id, member_role, status, created_at)
            VALUES (?, ?, 'DRIVER', 'ACTIVE', ?)
        """, (organization_id, user_id, rescueiq.utc_text()))
        unit = db.execute("""
            INSERT INTO organization_units(organization_id, unit_name, unit_type, availability, created_at)
            VALUES (?, 'History unit', 'AMBULANCE', 'OFFLINE', ?) RETURNING id
        """, (organization_id, rescueiq.utc_text())).fetchone()
        unit_id = unit[0]
        db.executemany("""
            INSERT INTO vehicle_location_history(unit_id, latitude, longitude, accuracy, recorded_at)
            VALUES (?, 25.4, 68.3, 10, ?)
        """, [(unit_id, f"2026-12-30T00:{i // 60:02d}:{i % 60:02d}")
              for i in range(network.MAX_LOCATION_HISTORY_PER_UNIT + 5)])
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")
    update = client.post(
        f"/api/network/units/{unit_id}/location",
        json={"latitude": 25.396, "longitude": 68.357, "accuracy": 12},
    )
    assert update.status_code == 200
    with rescueiq.connect() as db:
        count = db.execute(
            "SELECT COUNT(*) FROM vehicle_location_history WHERE unit_id=?", (unit_id,)
        ).fetchone()[0]
    assert count == network.MAX_LOCATION_HISTORY_PER_UNIT


def test_network_mutations_require_csrf():
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")
    response = client.post("/api/network/organizations", json={"name": "No CSRF"})
    assert response.status_code == 400


def test_organization_review_rejects_invalid_state_transition(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    admin = rescueiq.app.test_client()
    _session(admin, 1, "admin", "Test Admin")
    user_id = _create_user()
    applicant = rescueiq.app.test_client()
    _session(applicant, user_id, "user", "Network Test User")
    created = applicant.post("/api/network/organizations", json={
        "name": "Rejected before approval",
        "organization_type": "NGO",
        "province": "Sindh",
        "district": "Hyderabad",
        "contact_email": "ngo@example.test",
        "authorized_representative": "Test Authorized Representative",
        "representative_designation": "Director",
        "authorization_basis": "OWNER",
        "authorization_confirmed": True,
    })
    organization_id = created.get_json()["organization_id"]
    rejected = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "REJECT", "note": "Registration evidence was not accepted."},
    )
    assert rejected.status_code == 200
    reactivate_rejected = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "REACTIVATE"},
    )
    assert reactivate_rejected.status_code == 409


def test_network_portal_template_compiles():
    template = rescueiq.app.jinja_env.get_template("network.html")
    assert template is not None


def test_all_jinja_templates_compile():
    for template_name in rescueiq.app.jinja_env.list_templates():
        assert rescueiq.app.jinja_env.get_template(template_name) is not None


def test_static_css_and_javascript_have_no_jinja_delimiter_collisions():
    static_root = Path(rescueiq.app.static_folder)
    collisions = []
    for pattern in ("**/*.css", "**/*.js"):
        for path in static_root.glob(pattern):
            source = path.read_text(encoding="utf-8")
            if "{{" in source or "{%" in source:
                collisions.append(str(path.relative_to(static_root)))
    assert collisions == []


def test_organization_network_schema_is_additive():
    with rescueiq.connect() as db:
        tables = {
            row["name"] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert {
        "organizations", "organization_members", "organization_units",
        "dispatch_requests", "vehicle_location_history", "organization_unit_devices",
        "organization_device_telemetry_receipts", "network_conversations", "network_messages",
        "organization_conversation_reads", "organization_evidence",
    }.issubset(tables)


def test_old_dispatch_schema_migrates_additively_and_repeatedly():
    with tempfile.TemporaryDirectory(prefix="rescueiq-network-migration-") as folder:
        database_path = Path(folder) / "network.sqlite3"

        @contextmanager
        def connect():
            db = sqlite3.connect(database_path)
            db.row_factory = sqlite3.Row
            try:
                yield db
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()

        with connect() as db:
            db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
            db.execute("CREATE TABLE incidents (id INTEGER PRIMARY KEY)")
            db.execute("""
                CREATE TABLE dispatch_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id INTEGER NOT NULL REFERENCES incidents(id),
                    organization_id INTEGER NOT NULL REFERENCES organizations(id),
                    requested_by INTEGER NOT NULL REFERENCES users(id),
                    status TEXT NOT NULL DEFAULT 'PENDING', message TEXT,
                    response_note TEXT, created_at TEXT NOT NULL, responded_at TEXT,
                    UNIQUE(incident_id, organization_id)
                )
            """)

        network.init_organization_schema(connect)
        network.init_organization_schema(connect)
        with connect() as db:
            columns = {
                row["name"] for row in db.execute("PRAGMA table_info(dispatch_requests)").fetchall()
            }
            indexes = {
                row["name"] for row in db.execute("PRAGMA index_list(dispatch_requests)").fetchall()
            }
        assert {"unit_id", "confirmed_by", "confirmed_at", "confirmation_note"}.issubset(columns)
        assert "idx_dispatch_confirmed_unit" in indexes
        assert "idx_dispatch_status_id" in indexes


def test_unit_device_credentials_are_scoped_revocable_and_sequence_protected(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    owner_id = _create_user()
    with rescueiq.connect() as db:
        organization = db.execute("""
            INSERT INTO organizations(name, organization_type, province, district,
                contact_email, status, created_by, created_at)
            VALUES ('Device test agency', 'RESCUE_SERVICE', 'Sindh', 'Hyderabad',
                'device@example.test', 'ACTIVE', ?, ?) RETURNING id
        """, (owner_id, rescueiq.utc_text())).fetchone()
        organization_id = organization[0]
        db.execute("""
            INSERT INTO organization_members(organization_id, user_id, member_role, status, created_at)
            VALUES (?, ?, 'OWNER', 'ACTIVE', ?)
        """, (organization_id, owner_id, rescueiq.utc_text()))
        unit = db.execute("""
            INSERT INTO organization_units(organization_id, unit_name, unit_type, availability, created_at)
            VALUES (?, 'Device Ambulance', 'AMBULANCE', 'OFFLINE', ?) RETURNING id
        """, (organization_id, rescueiq.utc_text())).fetchone()
        unit_id = unit[0]

    owner = rescueiq.app.test_client()
    _session(owner, owner_id, "user", "Network Test Owner")
    enrolled = owner.post(
        f"/api/network/units/{unit_id}/devices",
        json={"device_name": "Ambulance tablet"},
    )
    assert enrolled.status_code == 201
    body = enrolled.get_json()
    device_id = body["device_id"]
    token = body["device_token"]
    assert token and len(token) >= 40
    with rescueiq.connect() as db:
        stored = db.execute(
            "SELECT token_hash, status FROM organization_unit_devices WHERE id=?", (device_id,)
        ).fetchone()
    assert stored["token_hash"] == network.hashlib.sha256(token.encode()).hexdigest()
    assert token not in stored["token_hash"]

    endpoint = f"/api/network/devices/{device_id}/location"
    status_endpoint = f"/api/network/devices/{device_id}/status"
    unauthorized_status = owner.get(status_endpoint)
    assert unauthorized_status.status_code == 401
    initial_status = owner.get(
        status_endpoint, headers={"Authorization": f"Bearer {token}"},
    )
    assert initial_status.status_code == 200
    assert initial_status.get_json()["last_sequence"] == 0
    assert initial_status.headers.get("Cache-Control") == "no-store, private"
    assert initial_status.headers.get("Pragma") == "no-cache"
    for invalid_sequence in (1.5, True, "1.5", "9" * 5000, 0, -1, 2**63):
        invalid = owner.post(
            endpoint, headers={"Authorization": f"Bearer {token}"},
            json={"latitude": 25.396, "longitude": 68.357, "sequence": invalid_sequence},
        )
        assert invalid.status_code == 400
    for invalid_gps in (
        {"latitude": True, "longitude": 68.357, "sequence": 1},
        {"latitude": 25.396, "longitude": False, "sequence": 1},
        {"latitude": 25.396, "longitude": 68.357, "accuracy": True, "sequence": 1},
    ):
        invalid = owner.post(
            endpoint, headers={"Authorization": f"Bearer {token}"}, json=invalid_gps,
        )
        assert invalid.status_code == 400
    missing = owner.post(endpoint, json={
        "latitude": 25.396, "longitude": 68.357, "sequence": 1,
    })
    assert missing.status_code == 401
    empty_capture_time = owner.post(
        endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "latitude": 25.396, "longitude": 68.357, "sequence": 1, "recorded_at": "",
        },
    )
    assert empty_capture_time.status_code == 400
    accepted_payload = {
        "latitude": 25.396, "longitude": 68.357, "accuracy": 10,
        "sequence": 1, "recorded_at": "2026-12-30T10:00:00+00:00",
    }
    accepted = owner.post(
        endpoint, headers={"Authorization": f"Bearer {token}"}, json=accepted_payload,
    )
    assert accepted.status_code == 200
    assert accepted.get_json()["updated_current_location"] is True
    synced_status = owner.get(
        status_endpoint, headers={"Authorization": f"Bearer {token}"},
    )
    assert synced_status.status_code == 200
    assert synced_status.get_json()["last_sequence"] == 1
    assert synced_status.get_json()["revoked"] is False
    replay = owner.post(
        endpoint, headers={"Authorization": f"Bearer {token}"}, json=accepted_payload,
    )
    assert replay.status_code == 200
    assert replay.get_json()["duplicate"] is True
    precision_collision = owner.post(
        endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            **accepted_payload, "latitude": 25.396000001,
        },
    )
    assert precision_collision.status_code == 409
    changed_replay = owner.post(
        endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            **accepted_payload, "latitude": 25.397,
        },
    )
    assert changed_replay.status_code == 409
    next_point = owner.post(endpoint, headers={"Authorization": f"Bearer {token}"}, json={
        "latitude": 25.397, "longitude": 68.358, "sequence": 2,
    })
    assert next_point.status_code == 200
    # A retry for an older sequence is still acknowledged while its receipt
    # remains in the bounded retention window, even after newer telemetry.
    delayed_retry = owner.post(
        endpoint, headers={"Authorization": f"Bearer {token}"}, json=accepted_payload,
    )
    assert delayed_retry.status_code == 200
    assert delayed_retry.get_json()["duplicate"] is True

    # A delayed offline point may be retained for history, but must not move
    # the live unit marker backwards after a newer point has arrived.
    with rescueiq.connect() as db:
        before = db.execute(
            "SELECT latitude, longitude, last_seen_at FROM organization_units WHERE id=?",
            (unit_id,),
        ).fetchone()
    delayed_time = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    delayed = owner.post(
        endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "latitude": 25.300, "longitude": 68.200, "accuracy": 15,
            "sequence": 3, "recorded_at": delayed_time,
        },
    )
    assert delayed.status_code == 200
    assert delayed.get_json()["stored"] is True
    assert delayed.get_json()["updated_current_location"] is False
    with rescueiq.connect() as db:
        after = db.execute(
            "SELECT latitude, longitude, last_seen_at FROM organization_units WHERE id=?",
            (unit_id,),
        ).fetchone()
        history_count = db.execute(
            "SELECT COUNT(*) FROM vehicle_location_history WHERE unit_id=?", (unit_id,)
        ).fetchone()[0]
    assert tuple(after) == tuple(before)
    assert history_count >= 3

    batch_endpoint = f"/api/network/devices/{device_id}/locations/batch"
    for invalid_batch_point in (
        {"latitude": 25.401, "longitude": 68.361, "sequence": "9" * 5000},
        {"latitude": True, "longitude": 68.361, "sequence": 4},
        {"latitude": 25.401, "longitude": False, "sequence": 4},
        {"latitude": 25.401, "longitude": 68.361, "accuracy": True, "sequence": 4},
    ):
        invalid_batch_gps = owner.post(
            batch_endpoint, headers={"Authorization": f"Bearer {token}"},
            json={"locations": [invalid_batch_point]},
        )
        assert invalid_batch_gps.status_code == 400
    empty_batch_capture_time = owner.post(
        batch_endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "locations": [
                {"latitude": 25.401, "longitude": 68.361, "sequence": 4, "recorded_at": ""},
            ],
        },
    )
    assert empty_batch_capture_time.status_code == 400
    batch = owner.post(
        batch_endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "locations": [
                {"latitude": 25.401, "longitude": 68.361, "accuracy": 12, "sequence": 4},
                {"latitude": 25.402, "longitude": 68.362, "accuracy": 10, "sequence": 5},
            ],
        },
    )
    assert batch.status_code == 200
    assert batch.get_json()["stored_count"] == 2
    assert batch.get_json()["last_sequence"] == 5

    # Replaying the exact retained batch is acknowledged without duplicate writes.
    replay = owner.post(
        batch_endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "locations": [
                {"latitude": 25.401, "longitude": 68.361, "accuracy": 12, "sequence": 4},
                {"latitude": 25.402, "longitude": 68.362, "accuracy": 10, "sequence": 5},
            ],
        },
    )
    assert replay.status_code == 200
    assert replay.get_json()["duplicate_count"] == 2
    precision_collision_batch = owner.post(
        batch_endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "locations": [
                {"latitude": 25.401000001, "longitude": 68.361, "accuracy": 12, "sequence": 4},
            ],
        },
    )
    assert precision_collision_batch.status_code == 409
    mixed_retry = owner.post(
        batch_endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "locations": [
                {"latitude": 25.402, "longitude": 68.362, "accuracy": 10, "sequence": 5},
                {"latitude": 25.404, "longitude": 68.364, "accuracy": 8, "sequence": 6},
            ],
        },
    )
    assert mixed_retry.status_code == 200
    assert mixed_retry.get_json()["duplicate_count"] == 1
    assert mixed_retry.get_json()["stored_count"] == 1

    invalid_batch = owner.post(
        batch_endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "locations": [
                {"latitude": 25.403, "longitude": 68.363, "sequence": 7},
                {"latitude": 999, "longitude": 68.364, "sequence": 8},
            ],
        },
    )
    assert invalid_batch.status_code == 400
    assert owner.post(batch_endpoint, json={"locations": []}).status_code == 401
    unordered_batch = owner.post(
        batch_endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "locations": [
                {"latitude": 25.405, "longitude": 68.365, "sequence": 8},
                {"latitude": 25.406, "longitude": 68.366, "sequence": 7},
            ],
        },
    )
    assert unordered_batch.status_code == 400
    oversized_batch = owner.post(
        batch_endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "locations": [
                {"latitude": 25.4, "longitude": 68.3, "sequence": seq}
                for seq in range(7, 108)
            ],
        },
    )
    assert oversized_batch.status_code == 400
    conflicting_retry = owner.post(
        batch_endpoint, headers={"Authorization": f"Bearer {token}"}, json={
            "locations": [
                {"latitude": 25.499, "longitude": 68.499, "accuracy": 10, "sequence": 5},
            ],
        },
    )
    assert conflicting_retry.status_code == 409
    with rescueiq.connect() as db:
        assert db.execute(
            "SELECT last_sequence FROM organization_unit_devices WHERE id=?", (device_id,)
         ).fetchone()[0] == 6

    # Simulate a long-running device and verify old idempotency receipts are
    # pruned while the monotonic sequence watermark still rejects old points.
    with rescueiq.connect() as db:
        db.executemany("""
            INSERT INTO organization_device_telemetry_receipts(
                device_id, sequence, payload_hash, recorded_at,
                updated_current_location, received_at
            ) VALUES (?, ?, ?, ?, 0, ?)
        """, [
            (device_id, seq, f"{seq:064x}", "2026-12-30T10:00:00+00:00",
             rescueiq.utc_text())
            for seq in range(7, 2007)
        ])
        db.execute(
            "UPDATE organization_unit_devices SET last_sequence=2006 WHERE id=?",
            (device_id,),
        )
    latest = owner.post(endpoint, headers={"Authorization": f"Bearer {token}"}, json={
        "latitude": 25.399, "longitude": 68.360, "sequence": 2007,
    })
    assert latest.status_code == 200
    with rescueiq.connect() as db:
        receipt_count = db.execute(
            "SELECT COUNT(*) FROM organization_device_telemetry_receipts WHERE device_id=?",
            (device_id,),
        ).fetchone()[0]
        oldest_receipt = db.execute(
            "SELECT MIN(sequence) FROM organization_device_telemetry_receipts WHERE device_id=?",
            (device_id,),
        ).fetchone()[0]
    assert receipt_count == network.MAX_TELEMETRY_RECEIPTS_PER_DEVICE
    assert oldest_receipt == 8
    # A sequence older than the retained receipt window remains rejected;
    # it must not be accepted as new data after its acknowledgement expires.
    expired_retry = owner.post(endpoint, headers={"Authorization": f"Bearer {token}"}, json={
        "latitude": 25.300, "longitude": 68.200, "accuracy": 15,
        "sequence": 3, "recorded_at": delayed_time,
    })
    assert expired_retry.status_code == 409

    revoked = owner.delete(f"/api/network/devices/{device_id}")
    assert revoked.status_code == 200
    after_revoke = owner.post(endpoint, headers={"Authorization": f"Bearer {token}"}, json={
        "latitude": 25.398, "longitude": 68.359, "sequence": 4,
    })
    assert after_revoke.status_code == 401
    with rescueiq.connect() as db:
        stored = db.execute(
            "SELECT status, revoked_at FROM organization_unit_devices WHERE id=?", (device_id,)
        ).fetchone()
    assert stored["status"] == "REVOKED"
    assert stored["revoked_at"] is not None
    revoked_status = owner.get(
        status_endpoint, headers={"Authorization": f"Bearer {token}"},
    )
    assert revoked_status.status_code == 401
    # Revocation is idempotent and must not reactivate or alter the credential.
    repeated_revoke = owner.delete(f"/api/network/devices/{device_id}")
    assert repeated_revoke.status_code == 200
    assert repeated_revoke.get_json()["status"] == "REVOKED"



def test_unit_device_list_is_role_scoped_and_never_returns_token_hash(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    owner_id = _create_user()
    driver_id = _create_user()
    outsider_id = _create_user()
    with rescueiq.connect() as db:
        organization = db.execute("""
            INSERT INTO organizations(name, organization_type, province, district,
                contact_email, status, created_by, created_at)
            VALUES ('Device list agency', 'RESCUE_SERVICE', 'Sindh', 'Hyderabad',
                'devices@example.test', 'ACTIVE', ?, ?) RETURNING id
        """, (owner_id, rescueiq.utc_text())).fetchone()
        organization_id = organization[0]
        db.execute("""
            INSERT INTO organization_members(organization_id, user_id, member_role, status, created_at)
            VALUES (?, ?, 'OWNER', 'ACTIVE', ?), (?, ?, 'DRIVER', 'ACTIVE', ?)
        """, (organization_id, owner_id, rescueiq.utc_text(),
              organization_id, driver_id, rescueiq.utc_text()))
        unit = db.execute("""
            INSERT INTO organization_units(organization_id, unit_name, unit_type, availability, created_at)
            VALUES (?, 'Device list unit', 'AMBULANCE', 'OFFLINE', ?) RETURNING id
        """, (organization_id, rescueiq.utc_text())).fetchone()
        unit_id = unit[0]
        db.execute("""
            INSERT INTO organization_unit_devices(
                unit_id, device_name, token_hash, status, created_by, created_at
            ) VALUES (?, 'Tablet', ?, 'ACTIVE', ?, ?)
        """, (unit_id, "a" * 64, owner_id, rescueiq.utc_text()))
    endpoint = f"/api/network/units/{unit_id}/devices"
    owner = rescueiq.app.test_client()
    _session(owner, owner_id, "user", "Owner")
    response = owner.get(endpoint)
    assert response.status_code == 200
    device = response.get_json()["devices"][0]
    assert device["device_name"] == "Tablet"
    assert device["status"] == "ACTIVE"
    assert device["last_sequence"] == 0
    assert "token_hash" not in device
    assert "device_token" not in device

    driver = rescueiq.app.test_client()
    _session(driver, driver_id, "user", "Driver")
    assert driver.get(endpoint).status_code == 403
    outsider = rescueiq.app.test_client()
    _session(outsider, outsider_id, "user", "Outsider")
    assert outsider.get(endpoint).status_code == 403



def test_admin_evidence_rescan_quarantines_infected_objects_and_blocks_download(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    evidence_store = _MemoryEvidenceStore()
    monkeypatch.setattr(network, "_evidence_store", lambda: ("s3", "private-test-bucket", evidence_store))
    scan_results = iter(["CLEAN", "INFECTED", "CLEAN"])
    monkeypatch.setattr(network, "_scan_evidence", lambda stream, expected_sha256=None: next(scan_results))
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Network Test User")
    created = client.post("/api/network/organizations", json={
        "name": "Evidence rescan test", "organization_type": "NGO",
        "province": "Sindh", "district": "Hyderabad",
        "contact_email": "rescan@example.test",
        "authorized_representative": "Test Authorized Representative",
        "representative_designation": "Director",
        "authorization_basis": "OWNER",
        "authorization_confirmed": True,
    })
    organization_id = created.get_json()["organization_id"]
    uploaded = client.post(
        f"/api/network/organizations/{organization_id}/evidence",
        data={"document": (io.BytesIO(_minimal_pdf_bytes("Rescan test document")), "evidence.pdf")},
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 201
    evidence_id = uploaded.get_json()["evidence_id"]

    admin = rescueiq.app.test_client()
    _session(admin, 1, "admin", "Test Admin")
    infected = admin.post(f"/api/network/admin/evidence/{evidence_id}/rescan", json={})
    assert infected.status_code == 200
    assert infected.get_json()["scan_status"] == "QUARANTINED"
    unsafe_approval = admin.post(
        f"/api/network/admin/evidence/{evidence_id}/review",
        json={"decision": "APPROVE", "note": "Should remain blocked"},
    )
    assert unsafe_approval.status_code == 409
    blocked = admin.get(f"/api/network/evidence/{evidence_id}/download")
    assert blocked.status_code == 423

    clean = admin.post(f"/api/network/admin/evidence/{evidence_id}/rescan", json={})
    assert clean.status_code == 200
    assert clean.get_json()["scan_status"] == "CLEAN"
    restored = admin.get(f"/api/network/evidence/{evidence_id}/download")
    assert restored.status_code == 200



def test_legacy_evidence_without_scan_metadata_is_marked_unknown(tmp_path):
    database_path = tmp_path / "legacy-network.sqlite3"

    @contextmanager
    def legacy_connect():
        db = sqlite3.connect(database_path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    with legacy_connect() as db:
        db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
        db.execute("CREATE TABLE incidents (id INTEGER PRIMARY KEY)")
        db.execute("""
            CREATE TABLE organizations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                organization_type TEXT NOT NULL,
                registration_number TEXT,
                province TEXT NOT NULL,
                district TEXT NOT NULL,
                service_area TEXT,
                contact_email TEXT NOT NULL,
                contact_phone TEXT,
                status TEXT NOT NULL DEFAULT 'PENDING',
                created_by INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                reviewed_by INTEGER,
                reviewed_at TEXT,
                review_note TEXT
            )
        """)
        db.execute("""
            CREATE TABLE organization_evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                organization_id INTEGER NOT NULL REFERENCES organizations(id),
                uploaded_by INTEGER NOT NULL REFERENCES users(id),
                object_key TEXT NOT NULL UNIQUE,
                original_filename TEXT NOT NULL,
                content_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                created_at TEXT NOT NULL,
                reviewed_by INTEGER,
                reviewed_at TEXT,
                review_note TEXT
            )
        """)
        db.execute("INSERT INTO users(id) VALUES (7)")
        db.execute("""
            INSERT INTO organizations(name, organization_type, province, district,
                contact_email, created_by, created_at)
            VALUES ('Legacy agency', 'NGO', 'Sindh', 'Hyderabad',
                'legacy@example.test', 7, '2026-01-01T00:00:00Z')
        """)
        db.execute("""
            INSERT INTO organization_evidence(organization_id, uploaded_by, object_key,
                original_filename, content_type, size_bytes, sha256, created_at)
            VALUES (1, 7, 'legacy/evidence.pdf', 'evidence.pdf', 'application/pdf',
                100, 'abc123', '2026-01-01T00:00:00Z')
        """)

    network.init_organization_schema(legacy_connect)
    with legacy_connect() as db:
        legacy = db.execute(
            "SELECT scan_status, scanned_at FROM organization_evidence WHERE id=1"
        ).fetchone()
    assert legacy["scan_status"] == "UNKNOWN"
    assert legacy["scanned_at"] is None



def test_device_telemetry_is_disabled_when_organization_is_suspended(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    owner_id = _create_user()
    token = "suspended-organization-device-token"
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with rescueiq.connect() as db:
        organization = db.execute("""
            INSERT INTO organizations(name, organization_type, province, district,
                contact_email, status, created_by, created_at)
            VALUES ('Suspended device agency', 'RESCUE_SERVICE', 'Sindh', 'Hyderabad',
                'suspended-device@example.test', 'ACTIVE', ?, ?) RETURNING id
        """, (owner_id, rescueiq.utc_text())).fetchone()
        unit = db.execute("""
            INSERT INTO organization_units(organization_id, unit_name, unit_type, created_at)
            VALUES (?, 'Suspended unit', 'AMBULANCE', ?) RETURNING id
        """, (organization[0], rescueiq.utc_text())).fetchone()
        device = db.execute("""
            INSERT INTO organization_unit_devices(
                unit_id, device_name, token_hash, status, created_by, created_at
            ) VALUES (?, 'Field tablet', ?, 'ACTIVE', ?, ?) RETURNING id
        """, (unit[0], token_hash, owner_id, rescueiq.utc_text())).fetchone()
        db.execute("UPDATE organizations SET status='SUSPENDED' WHERE id=?", (organization[0],))

    client = rescueiq.app.test_client()
    headers = {"Authorization": f"Bearer {token}"}
    device_id = device[0]
    assert client.get(
        f"/api/network/devices/{device_id}/status", headers=headers
    ).status_code == 403
    assert client.post(
        f"/api/network/devices/{device_id}/location",
        headers=headers,
        json={"sequence": 1, "latitude": 25.3960, "longitude": 68.3578},
    ).status_code == 403
    assert client.post(
        f"/api/network/devices/{device_id}/locations/batch",
        headers=headers,
        json={"locations": [{
            "sequence": 2, "latitude": 25.3961, "longitude": 68.3579,
        }]},
    ).status_code == 403
    assert client.post(
        f"/api/network/devices/{device_id}/heartbeat",
        headers=headers,
        json={},
    ).status_code == 403
    with rescueiq.connect() as db:
        stored = db.execute(
            "SELECT last_sequence FROM organization_unit_devices WHERE id=?", (device_id,)
        ).fetchone()
        unit_location = db.execute(
            "SELECT latitude, longitude FROM organization_units WHERE id=?", (unit[0],)
        ).fetchone()
    assert stored["last_sequence"] == 0
    assert unit_location["latitude"] is None
    assert unit_location["longitude"] is None

def test_field_device_heartbeat_authenticates_and_returns_sync_watermark(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    owner_id = _create_user()
    token = "field-device-heartbeat-token"
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with rescueiq.connect() as db:
        organization = db.execute("""
            INSERT INTO organizations(name, organization_type, province, district,
                contact_email, status, created_by, created_at)
            VALUES ('Heartbeat agency', 'RESCUE_SERVICE', 'Sindh', 'Hyderabad',
                'heartbeat@example.test', 'ACTIVE', ?, ?) RETURNING id
        """, (owner_id, rescueiq.utc_text())).fetchone()
        unit = db.execute("""
            INSERT INTO organization_units(organization_id, unit_name, unit_type, created_at)
            VALUES (?, 'Heartbeat ambulance', 'AMBULANCE', ?) RETURNING id
        """, (organization[0], rescueiq.utc_text())).fetchone()
        device = db.execute("""
            INSERT INTO organization_unit_devices(
                unit_id, device_name, token_hash, status, created_by, created_at, last_sequence
            ) VALUES (?, 'Field tablet', ?, 'ACTIVE', ?, ?, 17) RETURNING id
        """, (unit[0], token_hash, owner_id, rescueiq.utc_text())).fetchone()

    client = rescueiq.app.test_client()
    endpoint = f"/api/network/devices/{device[0]}/heartbeat"
    denied = client.post(endpoint, json={}, headers={"Authorization": "Bearer wrong-token"})
    assert denied.status_code == 401

    response = client.post(endpoint, json={}, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["device_id"] == device[0]
    assert payload["unit_id"] == unit[0]
    assert payload["last_sequence"] == 17
    assert payload["max_batch_size"] == 100
    assert payload["sync_endpoint"].endswith("/locations/batch")
    assert response.headers["Cache-Control"] == "no-store, private"
    with rescueiq.connect() as db:
        stored = db.execute(
            "SELECT last_seen_at FROM organization_unit_devices WHERE id=?", (device[0],)
        ).fetchone()
    assert stored["last_seen_at"] == payload["server_time"]
    with rescueiq.connect() as db:
        db.execute(
            "UPDATE organization_unit_devices SET status='REVOKED', revoked_at=? WHERE id=?",
            (rescueiq.utc_text(), device[0]),
        )
    revoked = client.post(endpoint, json={}, headers={"Authorization": f"Bearer {token}"})
    assert revoked.status_code == 401




def test_field_device_rename_is_role_scoped_audited_and_does_not_rotate_token(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    owner_id = _create_user()
    outsider_id = _create_user()
    token = "field-device-rename-stable-token"
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with rescueiq.connect() as db:
        organization = db.execute("""
            INSERT INTO organizations(name, organization_type, province, district,
                contact_email, status, created_by, created_at)
            VALUES ('Rename agency', 'RESCUE_SERVICE', 'Sindh', 'Hyderabad',
                'rename@example.test', 'ACTIVE', ?, ?) RETURNING id
        """, (owner_id, rescueiq.utc_text())).fetchone()
        organization_id = organization[0]
        db.execute("""
            INSERT INTO organization_members(
                organization_id, user_id, member_role, status, created_at
            ) VALUES (?, ?, 'OWNER', 'ACTIVE', ?)
        """, (organization_id, owner_id, rescueiq.utc_text()))
        unit = db.execute("""
            INSERT INTO organization_units(organization_id, unit_name, unit_type, created_at)
            VALUES (?, 'Rename ambulance', 'AMBULANCE', ?) RETURNING id
        """, (organization_id, rescueiq.utc_text())).fetchone()
        device = db.execute("""
            INSERT INTO organization_unit_devices(
                unit_id, device_name, token_hash, status, created_by, created_at
            ) VALUES (?, 'Old tablet name', ?, 'ACTIVE', ?, ?) RETURNING id
        """, (unit[0], token_hash, owner_id, rescueiq.utc_text())).fetchone()

    device_id = device[0]
    operator = rescueiq.app.test_client()
    _session(operator, owner_id, "user", "Device Owner")
    invalid = operator.patch(
        f"/api/network/devices/{device_id}", json={"device_name": " "},
    )
    assert invalid.status_code == 400
    renamed = operator.patch(
        f"/api/network/devices/{device_id}", json={"device_name": "North Sector Tablet"},
    )
    assert renamed.status_code == 200
    assert renamed.get_json()["device_name"] == "North Sector Tablet"

    outsider = rescueiq.app.test_client()
    _session(outsider, outsider_id, "user", "Outsider")
    denied = outsider.patch(
        f"/api/network/devices/{device_id}", json={"device_name": "Hijacked"},
    )
    assert denied.status_code == 403

    with rescueiq.connect() as db:
        stored = db.execute("""
            SELECT device_name, token_hash, status
            FROM organization_unit_devices WHERE id=?
        """, (device_id,)).fetchone()
    assert stored["device_name"] == "North Sector Tablet"
    assert stored["token_hash"] == token_hash
    assert stored["status"] == "ACTIVE"

    heartbeat = rescueiq.app.test_client().post(
        f"/api/network/devices/{device_id}/heartbeat",
        json={}, headers={"Authorization": f"Bearer {token}"},
    )
    assert heartbeat.status_code == 200


def test_field_device_token_rotation_invalidates_old_token_and_preserves_watermark(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    owner_id = _create_user()
    old_token = "field-device-token-before-rotation"
    old_hash = hashlib.sha256(old_token.encode("utf-8")).hexdigest()
    with rescueiq.connect() as db:
        organization = db.execute("""
            INSERT INTO organizations(name, organization_type, province, district,
                contact_email, status, created_by, created_at)
            VALUES ('Rotation agency', 'RESCUE_SERVICE', 'Sindh', 'Hyderabad',
                'rotation@example.test', 'ACTIVE', ?, ?) RETURNING id
        """, (owner_id, rescueiq.utc_text())).fetchone()
        organization_id = organization[0]
        db.execute("""
            INSERT INTO organization_members(
                organization_id, user_id, member_role, status, created_at
            ) VALUES (?, ?, 'OWNER', 'ACTIVE', ?)
        """, (organization_id, owner_id, rescueiq.utc_text()))
        unit = db.execute("""
            INSERT INTO organization_units(organization_id, unit_name, unit_type, created_at)
            VALUES (?, 'Rotation ambulance', 'AMBULANCE', ?) RETURNING id
        """, (organization_id, rescueiq.utc_text())).fetchone()
        device = db.execute("""
            INSERT INTO organization_unit_devices(
                unit_id, device_name, token_hash, status, created_by, created_at, last_sequence
            ) VALUES (?, 'Field tablet', ?, 'ACTIVE', ?, ?, 23) RETURNING id
        """, (unit[0], old_hash, owner_id, rescueiq.utc_text())).fetchone()

    operator = rescueiq.app.test_client()
    _session(operator, owner_id, "user", "Device Owner")
    device_id = device[0]
    rotated = operator.post(f"/api/network/devices/{device_id}/rotate-token", json={})
    assert rotated.status_code == 200
    payload = rotated.get_json()
    new_token = payload["device_token"]
    assert new_token and new_token != old_token
    assert payload["last_sequence"] == 23
    assert rotated.headers["Cache-Control"] == "no-store, private"

    endpoint = f"/api/network/devices/{device_id}/heartbeat"
    assert operator.post(
        endpoint, json={}, headers={"Authorization": f"Bearer {old_token}"},
    ).status_code == 401
    accepted = operator.post(
        endpoint, json={}, headers={"Authorization": f"Bearer {new_token}"},
    )
    assert accepted.status_code == 200
    assert accepted.get_json()["last_sequence"] == 23

    listed = operator.get(f"/api/network/units/{unit[0]}/devices")
    assert listed.status_code == 200
    listed_device = listed.get_json()["devices"][0]
    assert listed_device["status"] == "ACTIVE"
    assert "token_hash" not in listed_device
    assert "device_token" not in listed_device


def test_device_management_rejects_suspended_organizations_and_revoked_devices(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    owner_id = _create_user()
    token = "device-management-state-guard-token"
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with rescueiq.connect() as db:
        organization = db.execute("""
            INSERT INTO organizations(name, organization_type, province, district,
                contact_email, status, created_by, created_at)
            VALUES ('Device guard agency', 'RESCUE_SERVICE', 'Sindh', 'Hyderabad',
                'device-guard@example.test', 'ACTIVE', ?, ?) RETURNING id
        """, (owner_id, rescueiq.utc_text())).fetchone()
        organization_id = organization[0]
        db.execute("""
            INSERT INTO organization_members(
                organization_id, user_id, member_role, status, created_at
            ) VALUES (?, ?, 'OWNER', 'ACTIVE', ?)
        """, (organization_id, owner_id, rescueiq.utc_text()))
        unit = db.execute("""
            INSERT INTO organization_units(organization_id, unit_name, unit_type, created_at)
            VALUES (?, 'Guard ambulance', 'AMBULANCE', ?) RETURNING id
        """, (organization_id, rescueiq.utc_text())).fetchone()
        device = db.execute("""
            INSERT INTO organization_unit_devices(
                unit_id, device_name, token_hash, status, created_by, created_at
            ) VALUES (?, 'Guard tablet', ?, 'ACTIVE', ?, ?) RETURNING id
        """, (unit[0], token_hash, owner_id, rescueiq.utc_text())).fetchone()

    device_id = device[0]
    operator = rescueiq.app.test_client()
    _session(operator, owner_id, "user", "Device Owner")

    with rescueiq.connect() as db:
        db.execute(
            "UPDATE organizations SET status='SUSPENDED' WHERE id=?",
            (organization_id,),
        )

    suspended_rotation = operator.post(
        f"/api/network/devices/{device_id}/rotate-token", json={},
    )
    suspended_rename = operator.patch(
        f"/api/network/devices/{device_id}", json={"device_name": "Should Not Apply"},
    )
    assert suspended_rotation.status_code == 409
    assert suspended_rename.status_code == 409

    with rescueiq.connect() as db:
        db.execute(
            "UPDATE organizations SET status='ACTIVE' WHERE id=?",
            (organization_id,),
        )
        db.execute("""
            UPDATE organization_unit_devices
            SET status='REVOKED', revoked_at=?
            WHERE id=?
        """, (rescueiq.utc_text(), device_id))

    revoked_rotation = operator.post(
        f"/api/network/devices/{device_id}/rotate-token", json={},
    )
    revoked_rename = operator.patch(
        f"/api/network/devices/{device_id}", json={"device_name": "Should Not Apply"},
    )
    assert revoked_rotation.status_code == 409
    assert revoked_rename.status_code == 409

    with rescueiq.connect() as db:
        stored = db.execute("""
            SELECT device_name, token_hash, status
            FROM organization_unit_devices WHERE id=?
        """, (device_id,)).fetchone()
    assert stored["device_name"] == "Guard tablet"
    assert stored["token_hash"] == token_hash
    assert stored["status"] == "REVOKED"


def test_scheduled_evidence_worker_keeps_scanner_failures_blocked_and_recovers(monkeypatch):
    from scripts import rescan_organization_evidence as evidence_worker

    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)
    evidence_store = _MemoryEvidenceStore()
    monkeypatch.setattr(
        network, "_evidence_store",
        lambda: ("supabase", "private-worker-test-bucket", evidence_store),
    )
    monkeypatch.setattr(network, "_scan_evidence", lambda stream, expected_sha256=None: {"verdict": "CLEAN", "provider": "test"})

    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Worker Test User")
    created = client.post("/api/network/organizations", json={
        "name": "Scheduled worker test",
        "organization_type": "NGO",
        "province": "Sindh",
        "district": "Hyderabad",
        "contact_email": "scheduled-worker@example.test",
        "authorized_representative": "Test Authorized Representative",
        "representative_designation": "Director",
        "authorization_basis": "OWNER",
        "authorization_confirmed": True,
    })
    assert created.status_code == 201
    organization_id = created.get_json()["organization_id"]

    uploaded = client.post(
        f"/api/network/organizations/{organization_id}/evidence",
        data={"document": (
            io.BytesIO(_minimal_pdf_bytes("Worker rescan test document")),
            "worker-evidence.pdf",
        )},
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 201
    evidence_id = uploaded.get_json()["evidence_id"]

    with rescueiq.connect() as db:
        db.execute("""
            UPDATE organization_evidence
            SET scan_status='UNKNOWN', scanned_at=NULL,
                scan_token='abandoned-worker-claim',
                scan_claimed_at='2000-01-01T00:00:00'
            WHERE id=?
        """, (evidence_id,))

    def unavailable_scan(stream, expected_sha256=None):
        raise network.EvidenceMalwareScanUnavailable("scanner unavailable in regression test")

    monkeypatch.setattr(network, "_scan_evidence", unavailable_scan)
    assert evidence_worker.rescan_one(evidence_id) == "UNKNOWN"
    with rescueiq.connect() as db:
        blocked = db.execute("""
            SELECT scan_status, scan_token
            FROM organization_evidence WHERE id=?
        """, (evidence_id,)).fetchone()
    assert blocked["scan_status"] == "UNKNOWN"
    assert blocked["scan_token"] is None

    monkeypatch.setattr(network, "_scan_evidence", lambda stream, expected_sha256=None: {"verdict": "CLEAN", "provider": "test"})
    assert evidence_worker.rescan_one(evidence_id) == "CLEAN"
    with rescueiq.connect() as db:
        recovered = db.execute("""
            SELECT scan_status, scanned_at, scan_token
            FROM organization_evidence WHERE id=?
        """, (evidence_id,)).fetchone()
    assert recovered["scan_status"] == "CLEAN"
    assert recovered["scanned_at"]
    assert recovered["scan_token"] is None

    with rescueiq.connect() as db:
        db.execute("""
            UPDATE organization_evidence SET status='APPROVED' WHERE id=?
        """, (evidence_id,))
        db.execute("""
            UPDATE organizations SET status='ACTIVE' WHERE id=?
        """, (organization_id,))
        db.execute("""
            UPDATE organization_members SET status='ACTIVE'
            WHERE organization_id=? AND user_id=?
        """, (organization_id, user_id))

    monkeypatch.setattr(network, "_scan_evidence", lambda stream, expected_sha256=None: {"verdict": "INFECTED", "provider": "test"})
    assert evidence_worker.rescan_one(evidence_id) == "QUARANTINED"
    with rescueiq.connect() as db:
        suspended_org = db.execute(
            "SELECT status FROM organizations WHERE id=?", (organization_id,)
        ).fetchone()
        suspended_member = db.execute("""
            SELECT status, organization_suspension_restore FROM organization_members
            WHERE organization_id=? AND user_id=?
        """, (organization_id, user_id)).fetchone()
    assert suspended_org["status"] == "SUSPENDED"
    assert suspended_member["status"] == "SUSPENDED"
    assert suspended_member["organization_suspension_restore"] == 1

    # Automated workers must never clear a quarantine. Recovery requires
    # the explicit administrator rescan endpoint, which owns its own claim.
    assert evidence_worker.rescan_one(evidence_id) == "SKIPPED"
    with rescueiq.connect() as db:
        quarantined = db.execute("""
            SELECT scan_status FROM organization_evidence WHERE id=?
        """, (evidence_id,)).fetchone()
        still_suspended = db.execute("""
            SELECT status FROM organizations WHERE id=?
        """, (organization_id,)).fetchone()
        suspended_member = db.execute("""
            SELECT status, organization_suspension_restore FROM organization_members
            WHERE organization_id=? AND user_id=?
        """, (organization_id, user_id)).fetchone()
    assert quarantined["scan_status"] == "QUARANTINED"
    assert still_suspended["status"] == "SUSPENDED"
    assert suspended_member["status"] == "SUSPENDED"
    assert suspended_member["organization_suspension_restore"] == 1

    # A clean follow-up requires the explicit administrator rescan path.
    monkeypatch.setattr(
        network, "_scan_evidence",
        lambda stream, expected_sha256=None: {"verdict": "CLEAN", "provider": "test"},
    )
    admin = rescueiq.app.test_client()
    _session(admin, 1, "admin", "Test Admin")
    rescanned = admin.post(
        f"/api/network/admin/evidence/{evidence_id}/rescan"
    )
    assert rescanned.status_code == 200
    assert rescanned.get_json()["scan_status"] == "CLEAN"
    reactivated = admin.post(
        f"/api/network/admin/organizations/{organization_id}/review",
        json={"decision": "REACTIVATE", "note": "Clean administrator rescan"},
    )
    assert reactivated.status_code == 200
    with rescueiq.connect() as db:
        restored_member = db.execute("""
            SELECT status, organization_suspension_restore FROM organization_members
            WHERE organization_id=? AND user_id=?
        """, (organization_id, user_id)).fetchone()
    assert restored_member["status"] == "ACTIVE"
    assert restored_member["organization_suspension_restore"] == 0


def test_sse_notification_parser_rejects_unscoped_or_oversized_payloads():
    valid = json.dumps({"conversation_id": 12, "message_id": 88})
    assert network._parse_conversation_notification(valid, 12) == {
        "conversation_id": 12, "message_id": 88
    }
    invalid = [
        json.dumps({"conversation_id": 13, "message_id": 88}),
        json.dumps({"conversation_id": 12, "message_id": 0}),
        json.dumps({"conversation_id": True, "message_id": 88}),
        json.dumps({"conversation_id": 12, "message_id": "88"}),
        json.dumps({"conversation_id": 12, "message_id": 88, "body": "not allowed"}),
        "not-json",
        "x" * 4097,
        None,
    ]
    for payload in invalid:
        assert network._parse_conversation_notification(payload, 12) is None


def test_conversation_event_stream_fails_closed_without_redis_or_membership(monkeypatch):
    monkeypatch.delenv("RESCUEIQ_REALTIME_REDIS_URL", raising=False)
    monkeypatch.delenv("RESCUEIQ_RATE_LIMIT_STORAGE_URI", raising=False)
    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "SSE Test User")

    disabled = client.get("/api/network/conversations/999999/events")
    assert disabled.status_code == 503
    assert "not configured" in disabled.get_json()["error"].lower()

    monkeypatch.setenv("RESCUEIQ_REALTIME_REDIS_URL", "redis://127.0.0.1:6379/0")
    denied = client.get("/api/network/conversations/999999/events")
    assert denied.status_code == 403


def test_sse_event_frame_uses_real_protocol_delimiters():
    frame = network._sse_event_frame("message", {"conversation_id": 12, "message_id": 88})
    assert frame == (
        'event: message\n'
        'data: {"conversation_id":12,"message_id":88}\n\n'
    )
    assert r"\n" not in frame

def test_evidence_database_fallback_upload_rescan_and_download(monkeypatch):
    monkeypatch.setitem(rescueiq.app.config, "WTF_CSRF_ENABLED", False)

    def unavailable_storage():
        raise network.EvidenceStorageUnavailable("Storage credentials are not configured.")

    monkeypatch.setattr(network, "_evidence_store", unavailable_storage)
    validated_payloads = []

    def validate_database_payload(stream, expected_sha256=None):
        raw = stream.read()
        validated_payloads.append(raw)
        return network._scan_evidence_basic(io.BytesIO(raw), expected_sha256)

    monkeypatch.setattr(network, "_scan_evidence", validate_database_payload)

    user_id = _create_user()
    client = rescueiq.app.test_client()
    _session(client, user_id, "user", "Database Fallback User")
    created = client.post("/api/network/organizations", json={
        "name": "Database Fallback Rescue",
        "organization_type": "RESCUE_SERVICE",
        "province": "Sindh",
        "district": "Hyderabad",
        "contact_email": "fallback@example.test",
        "authorized_representative": "Fallback Test Representative",
        "representative_designation": "Coordinator",
        "authorization_basis": "OWNER",
        "authorization_confirmed": True,
        "registration_number": "DB-FALLBACK-001",
    })
    assert created.status_code == 201, created.get_json()
    organization_id = created.get_json()["organization_id"]
    pdf_bytes = _minimal_pdf_bytes("Database fallback evidence")

    uploaded = client.post(
        f"/api/network/organizations/{organization_id}/evidence",
        data={"document": (io.BytesIO(pdf_bytes), "fallback-license.pdf")},
        content_type="multipart/form-data",
    )
    assert uploaded.status_code == 201, uploaded.get_json()
    evidence_id = uploaded.get_json()["evidence_id"]

    with rescueiq.connect() as db:
        stored = db.execute("""
            SELECT object_key, content_bytes, sha256, scan_status, scan_provider
            FROM organization_evidence WHERE id=?
        """, (evidence_id,)).fetchone()
    assert stored["object_key"].startswith("database://")
    assert bytes(stored["content_bytes"]) == pdf_bytes
    assert stored["sha256"] == hashlib.sha256(pdf_bytes).hexdigest()
    assert stored["scan_status"] == "CLEAN"
    assert stored["scan_provider"] == "builtin_validation"

    # The scheduled worker must support the same database fallback as uploads,
    # downloads and the administrator-triggered rescan path.
    from scripts import rescan_organization_evidence as evidence_worker
    with rescueiq.connect() as db:
        db.execute("""
            UPDATE organization_evidence
            SET scan_status='UNKNOWN', scanned_at=NULL,
                scan_token='expired-scheduled-claim',
                scan_claimed_at='2000-01-01T00:00:00'
            WHERE id=?
        """, (evidence_id,))
    assert evidence_worker.rescan_one(evidence_id) == "CLEAN"
    with rescueiq.connect() as db:
        scheduled = db.execute("""
            SELECT scan_status, scan_token, content_bytes
            FROM organization_evidence WHERE id=?
        """, (evidence_id,)).fetchone()
    assert scheduled["scan_status"] == "CLEAN"
    assert scheduled["scan_token"] is None
    assert bytes(scheduled["content_bytes"]) == pdf_bytes
    assert validated_payloads[-1] == pdf_bytes

    admin = rescueiq.app.test_client()
    _session(admin, 1, "admin", "Test Admin")
    rescanned = admin.post(
        f"/api/network/admin/evidence/{evidence_id}/rescan", json={}
    )
    assert rescanned.status_code == 200, rescanned.get_json()
    assert rescanned.get_json()["scan_status"] == "CLEAN"
    assert validated_payloads[-1] == pdf_bytes

    downloaded = admin.get(f"/api/network/evidence/{evidence_id}/download")
    assert downloaded.status_code == 200
    assert downloaded.data == pdf_bytes
    assert downloaded.headers["X-Content-Type-Options"] == "nosniff"
