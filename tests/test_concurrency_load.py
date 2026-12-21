"""Concurrent signup regression test.

This exercises the real Flask registration route with independent clients and
addresses, so the per-IP abuse control does not mistake the load test for one
attacker. It verifies that every accepted account is durably written.
"""
import json
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from app import app, connect, limiter


def test_100_simultaneous_signups_are_saved_without_server_errors(tmp_path):
    run_id = uuid.uuid4().hex[:12]
    clients = []
    for index in range(100):
        client = app.test_client()
        remote_ip = f"198.18.{index // 256}.{index % 256}"
        page = client.get("/register", environ_base={"REMOTE_ADDR": remote_ip})
        assert page.status_code == 200
        match = re.search(
            r'<meta name="csrf-token" content="([^"]+)"',
            page.get_data(as_text=True),
        )
        assert match, "Registration page did not provide a CSRF token."
        clients.append((client, remote_ip, match.group(1), index))

    limiter.reset()
    start_gate = Barrier(len(clients))

    def submit_signup(item):
        client, remote_ip, token, index = item
        start_gate.wait(timeout=30)
        return client.post(
            "/register",
            data={
                "csrf_token": token,
                "name": f"Load Test User {index}",
                "email": f"load-{run_id}-{index}@example.test",
                "password": "Load-Test-Password-123!",
            },
            environ_base={"REMOTE_ADDR": remote_ip},
        ).status_code

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=100) as pool:
        statuses = list(pool.map(submit_signup, clients))
    elapsed_seconds = time.perf_counter() - started

    with connect() as db:
        saved = db.execute(
            "SELECT COUNT(*) FROM users WHERE email LIKE ?",
            (f"load-{run_id}-%@example.test",),
        ).fetchone()[0]

    report = {
        "scenario": "100 simultaneous signup POST requests",
        "requests": 100,
        "successful_redirects": statuses.count(302),
        "rate_limited": statuses.count(429),
        "server_errors": sum(1 for status in statuses if status >= 500),
        "other_statuses": {
            str(status): statuses.count(status)
            for status in sorted(set(statuses))
            if status not in (302, 429)
        },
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

    assert statuses == [302] * 100, report
    assert saved == 100, report
