"""Start several real app processes that share one database (test helper)."""
import os, socket, subprocess, sys, tempfile, time
import requests

ROOT = os.environ.get("APP_ROOT") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(workers, **extra):
    tmp = tempfile.mkdtemp()
    env = dict(os.environ, RESCUEIQ_ENV="development",
               SECRET_KEY="load-test-only-secret-key-shared-by-workers",
               RESCUEIQ_TRUSTED_PROXIES="1",
               RESCUEIQ_DB_PATH=f"{tmp}/main.db",
               RESCUEIQ_BUTTERFLY_DB_PATH=f"{tmp}/b.db",
               RESCUEIQ_DRONE_DB_PATH=f"{tmp}/d.db",
               RESCUEIQ_TEST_EMAIL_OTP_FILE=f"{tmp}/email-otp.jsonl", **extra)
    log = open(f"{tmp}/server.log", "a")
    procs, urls = [], []
    for _ in range(workers):  # started together, on an empty database
        port = free_port()
        procs.append(subprocess.Popen(
            [sys.executable, "-c",
             f"from app import app; app.run(port={port}, threaded=True)"],
            cwd=ROOT, env=env, stdout=log, stderr=log))
        urls.append(f"http://127.0.0.1:{port}")
    for proc, url in zip(procs, urls):
        for _ in range(300):
            try:
                requests.get(url + "/health/live", timeout=2)
                break
            except requests.RequestException:
                if proc.poll() is not None:
                    stop(procs)
                    raise SystemExit("FAIL: a worker crashed on startup\n"
                                     + open(f"{tmp}/server.log").read()[-1500:])
                time.sleep(0.2)
        else:
            stop(procs)
            raise SystemExit("FAIL: a worker did not start")
    return procs, urls, tmp


def stop(procs):
    for p in procs:
        p.terminate()
    for p in procs:
        p.wait()
