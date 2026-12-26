"""Concurrent, verified signup regression test.

Exercises the real email-verification flow with independent clients and IPs,
then confirms that every accepted account is durably created.
"""
import json
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Lock

import app as rescueiq
from app import app, connect, limiter

TOKEN_RE = re.compile(r'<meta name="csrf-token" content="([^"]+)"')


def token_for(client, path, remote_ip):
    page = client.get(path, environ_base={"REMOTE_ADDR": remote_ip})
    match = TOKEN_RE.search(page.get_data(as_text=True))
    assert match, f"{path} did not provide a CSRF token"
    return match.group(1)


def test_100_simultaneous_signups_are_saved_without_server_errors(tmp_path, monkeypatch):
    run_id = uuid.uuid4().hex[:12]
    sent_codes = {}
    codes_lock = Lock()
    monkeypatch.setattr(rescueiq, "SMTP_EMAIL_CONFIGURED", True)

    def capture_signup_code(email, code):
        with codes_lock:
            sent_codes[email] = code

    monkeypatch.setattr(rescueiq, "_send_signup_otp_email", capture_signup_code)

    clients = []
    for index in range(100):
        client = app.test_client()
        remote_ip = f"198.18.{index // 256}.{index % 256}"
        token = token_for(client, "/register", remote_ip)
        clients.append((client, remote_ip, token, index))

    limiter.reset()
    start_gate = Barrier(len(clients))

    def submit_signup(item):
        client, remote_ip, csrf, index = item
        email = f"load-{run_id}-{index}@example.test"
        start_gate.wait(timeout=30)
        response = client.post(
            "/register",
            data={
                "csrf_token": csrf,
                "first_name": "Load",
                "last_name": f"User{index}",
                "email": email,
                "password": "Load-Test-Password-123!",
                "confirm_password": "Load-Test-Password-123!",
            },
            environ_base={"REMOTE_ADDR": remote_ip},
        )
        return email, response.status_code

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=100) as pool:
        registrations = list(pool.map(submit_signup, clients))
    elapsed_seconds = time.perf_counter() - started

    verification_statuses = []
    for (client, remote_ip, _csrf, _index), (email, status) in zip(clients, registrations):
        assert status == 302
        verify_token = token_for(client, f"/verify-email?email={email}", remote_ip)
        verified = client.post(
            "/verify-email",
            data={"csrf_token": verify_token, "email": email, "code": sent_codes[email]},
            environ_base={"REMOTE_ADDR": remote_ip},
        )
        verification_statuses.append(verified.status_code)

    with connect() as db:
        saved = db.execute(
            "SELECT COUNT(*) FROM users WHERE email LIKE ?",
            (f"load-{run_id}-%@example.test",),
        ).fetchone()[0]

    report = {
        "scenario": "100 simultaneous verified signup requests",
        "requests": 100,
        "successful_signup_redirects": sum(status == 302 for _, status in registrations),
        "verified_accounts": verification_statuses.count(302),
        "rate_limited": sum(status == 429 for _, status in registrations),
        "server_errors": sum(status >= 500 for _, status in registrations),
        "accounts_saved": saved,
        "duration_seconds": round(elapsed_seconds, 3),
        "requests_per_second": round(100 / elapsed_seconds, 2) if elapsed_seconds else None,
    }
    report_path = Path(os.environ.get(
        "RESCUEIQ_CONCURRENCY_REPORT",
        "artifacts/concurrency-load-report.json",
    ))
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("CONCURRENCY_REPORT=" + json.dumps(report, sort_keys=True))

    assert [status for _, status in registrations] == [302] * 100, report
    assert verification_statuses == [302] * 100, report
    assert saved == 100, report
