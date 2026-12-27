"""Exercise 100 concurrent signups through real HTTP and four Gunicorn workers."""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import requests
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.test_mail import verify_signup


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    root = Path(__file__).resolve().parents[1]
    temp = Path(tempfile.mkdtemp(prefix="rescueiq-http-load-"))
    db_path = temp / "http-load.db"
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env.update({
        "RESCUEIQ_ENV": "development",
        "RESCUEIQ_DEMO_MODE": "0",
        "SECRET_KEY": "rescueiq-http-load-test-secret-key-32",
        "RESCUEIQ_DB_PATH": str(db_path),
        "RESCUEIQ_BUTTERFLY_DB_PATH": str(temp / "butterfly.db"),
        "RESCUEIQ_DRONE_DB_PATH": str(temp / "drone.db"),
        "RESCUEIQ_RATE_LIMIT_STORAGE_URI": "redis://127.0.0.1:6379/2",
        "RESCUEIQ_ENABLE_TEST_REMOTE_ADDR": "1",
        "RESCUEIQ_TEST_EMAIL_OTP_FILE": str(temp / "email-otp.jsonl"),
        "RESCUEIQ_ADMIN_EMAIL": "http-load-admin@example.test",
        "RESCUEIQ_ADMIN_PASSWORD": "CI-Only-Admin-Password-123!",
    })
    log_path = temp / "gunicorn.log"
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "gunicorn", "--workers", "4",
             "--threads", "2", "--bind", f"127.0.0.1:{port}",
             "--timeout", "60", "scripts.http_load_wsgi:app"],
            cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            for _ in range(160):
                if process.poll() is not None:
                    raise RuntimeError("Gunicorn exited before HTTP load test became ready.")
                try:
                    if requests.get(base_url + "/health/ready", timeout=1).status_code == 200:
                        break
                except requests.RequestException:
                    pass
                time.sleep(0.25)
            else:
                raise TimeoutError("Gunicorn did not become ready.")
            run_id = uuid.uuid4().hex[:12]
            gate = Barrier(100)

            def signup(index):
                client = requests.Session()
                remote_ip = f"198.19.{index // 256}.{index % 256 + 1}"
                headers = {"X-RescueIQ-Test-Remote-Addr": remote_ip}
                page = client.get(base_url + "/register", headers=headers, timeout=20)
                if page.status_code != 200:
                    return page.status_code
                match = re.search(
                    r'<meta name="csrf-token" content="([^"]+)"', page.text
                )
                if not match:
                    return 598
                gate.wait(timeout=45)
                email = f"http-{run_id}-{index}@example.test"
                response = client.post(
                    base_url + "/register",
                    headers=headers,
                    data={
                        "csrf_token": match.group(1),
                        "first_name": "HTTP",
                        "last_name": f"Load{index}",
                        "email": email,
                        "password": "Load-Test-Password-123!",
                        "confirm_password": "Load-Test-Password-123!",
                    },
                    timeout=45,
                    allow_redirects=False,
                )
                if response.status_code == 302:
                    return verify_signup(client, base_url, email, headers=headers,
                                         otp_path=str(temp / "email-otp.jsonl"))
                return response.status_code

            started = time.perf_counter()
            with ThreadPoolExecutor(max_workers=100) as pool:
                statuses = list(pool.map(signup, range(100)))
            duration = time.perf_counter() - started

            # Credential-stuffing simulation: same source IP must be throttled.
            bot = requests.Session()
            bot_headers = {"X-RescueIQ-Test-Remote-Addr": "198.18.0.10"}
            login_page = bot.get(base_url + "/login", headers=bot_headers, timeout=15)
            token_match = re.search(r'name="csrf_token" value="([^"]+)"', login_page.text)
            if login_page.status_code != 200 or not token_match:
                raise AssertionError("Could not obtain login CSRF token for bot-flood test.")
            bot_statuses = []
            for _ in range(6):
                response = bot.post(
                    base_url + "/login", headers=bot_headers,
                    data={"csrf_token": token_match.group(1),
                          "email": "bot-flood@example.test",
                          "password": "Definitely-Wrong-Password!"},
                    timeout=15, allow_redirects=False,
                )
                bot_statuses.append(response.status_code)

            # A separate source IP must remain usable.
            visitor = requests.Session()
            visitor_headers = {"X-RescueIQ-Test-Remote-Addr": "198.18.0.11"}
            visitor_page = visitor.get(base_url + "/login", headers=visitor_headers, timeout=15)
            visitor_token = re.search(r'name="csrf_token" value="([^"]+)"', visitor_page.text)
            if not visitor_token:
                raise AssertionError("Could not obtain independent visitor CSRF token.")
            visitor_response = visitor.post(
                base_url + "/login", headers=visitor_headers,
                data={"csrf_token": visitor_token.group(1),
                      "email": "visitor@example.test",
                      "password": "Wrong-Password-For-Test!"},
                timeout=15, allow_redirects=False,
            )
            health_status = requests.get(base_url + "/health/live", timeout=10).status_code
        finally:
            process.terminate()
            process.wait(timeout=15)

    import sqlite3
    with sqlite3.connect(db_path) as db:
        saved = db.execute(
            "SELECT COUNT(*) FROM users WHERE email LIKE ?",
            (f"http-{run_id}-%@example.test",),
        ).fetchone()[0]
    report = {
        "scenario": "100 simultaneous HTTP signup POSTs through four Gunicorn workers",
        "transport": "HTTP over loopback TCP",
        "workers": 4,
        "requests": 100,
        "successful_redirects": statuses.count(302),
        "rate_limited": statuses.count(429),
        "server_errors": sum(status >= 500 for status in statuses),
        "other_statuses": {
            str(status): statuses.count(status)
            for status in sorted(set(statuses)) if status not in (302, 429)
        },
        "accounts_saved": saved,
        "duration_seconds": round(duration, 3),
        "requests_per_second": round(100 / duration, 2) if duration else None,
        "bot_flood": {
            "same_ip_attempt_statuses": bot_statuses,
            "blocked_after_limit": bot_statuses[:5] == [200] * 5 and bot_statuses[5] == 429,
            "independent_visitor_status": visitor_response.status_code,
            "health_live_status": health_status,
        },
    }
    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/http-concurrency-load-report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print("HTTP_CONCURRENCY_REPORT=" + json.dumps(report, sort_keys=True))
    if (
        statuses != [302] * 100 or saved != 100
        or bot_statuses[:5] != [200] * 5 or bot_statuses[5] != 429
        or visitor_response.status_code != 200 or health_status != 200
    ):
        raise AssertionError(report)


if __name__ == "__main__":
    main()
