"""Check shared Redis rate limits across two separate Gunicorn app processes."""
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests
from redis import Redis


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ready(url, process):
    for _ in range(120):
        if process.poll() is not None:
            raise RuntimeError("Gunicorn exited before readiness.")
        try:
            if requests.get(url + "/health/ready", timeout=1).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.25)
    raise TimeoutError("Gunicorn readiness timed out.")


def main():
    root = Path(__file__).resolve().parents[1]
    tmp = Path(tempfile.mkdtemp(prefix="rescueiq-redis-check-"))
    redis_url = os.environ.get("RESCUEIQ_RATE_LIMIT_STORAGE_URI", "redis://127.0.0.1:6379/1")
    Redis.from_url(redis_url).flushdb()
    env = os.environ.copy()
    env.update({
        "RESCUEIQ_ENV": "development",
        "RESCUEIQ_DEMO_MODE": "0",
        "SECRET_KEY": "rescueiq-shared-redis-test-secret",
        "RESCUEIQ_RATE_LIMIT_STORAGE_URI": redis_url,
        "RESCUEIQ_DB_PATH": str(tmp / "app.db"),
        "RESCUEIQ_BUTTERFLY_DB_PATH": str(tmp / "butterfly.db"),
        "RESCUEIQ_DRONE_DB_PATH": str(tmp / "drone.db"),
        "RESCUEIQ_ADMIN_EMAIL": "ci-admin@example.test",
        "RESCUEIQ_ADMIN_PASSWORD": "CI-Only-Admin-Password-123!",
    })
    ports = [port(), port()]
    processes = []
    logs = []
    try:
        for i, p in enumerate(ports):
            log = (tmp / f"server-{i}.log").open("w")
            logs.append(log)
            proc = subprocess.Popen(
                [sys.executable, "-m", "gunicorn", "--workers", "1",
                 "--bind", f"127.0.0.1:{p}", "wsgi:app"],
                cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT,
            )
            processes.append(proc)
            ready(f"http://127.0.0.1:{p}", proc)

        session = requests.Session()
        first = f"http://127.0.0.1:{ports[0]}"
        second = f"http://127.0.0.1:{ports[1]}"
        page = session.get(first + "/login", timeout=10)
        token = re.search(r'<meta name="csrf-token" content="([^"]+)"', page.text)
        if not token:
            raise AssertionError("Missing CSRF token on login page.")
        statuses = []
        for i in range(6):
            target = first if i < 3 else second
            response = session.post(target + "/login", data={
                "csrf_token": token.group(1),
                "email": "nobody@example.test",
                "password": "incorrect-password",
            }, timeout=10)
            statuses.append(response.status_code)
        report = {"processes": 2, "requests_per_process": [3, 3], "statuses": statuses}
        Path("artifacts").mkdir(exist_ok=True)
        Path("artifacts/multiworker-rate-limit-report.json").write_text(
            __import__("json").dumps(report, indent=2) + "\n"
        )
        print("MULTIWORKER_REPORT=" + str(report))
        assert statuses == [200, 200, 200, 200, 200, 429], report
    finally:
        for proc in processes:
            proc.terminate()
        for proc in processes:
            proc.wait(timeout=10)
        for log in logs:
            log.close()


if __name__ == "__main__":
    main()
