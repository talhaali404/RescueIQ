"""Live proof: a bot flood gets blocked, and a real failure raises an alert."""
import json, os, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
import requests

ROOT = os.environ.get("APP_ROOT") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp()
received = []

class Hook(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        received.append((time.time(), json.loads(body)["text"]))
        self.send_response(200); self.end_headers()
    def log_message(self, *a): pass

hook = HTTPServer(("127.0.0.1", 0), Hook)
threading.Thread(target=hook.serve_forever, daemon=True).start()
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
env = dict(os.environ, RESCUEIQ_ENV="development", RESCUEIQ_TRUSTED_PROXIES="1",
           RESCUEIQ_DB_PATH=f"{tmp}/main.db",
           RESCUEIQ_BUTTERFLY_DB_PATH=f"{tmp}/b.db",
           RESCUEIQ_DRONE_DB_PATH=f"{tmp}/d.db",
           RESCUEIQ_ALERT_TELEGRAM_TOKEN="",
           RESCUEIQ_ALERT_WEBHOOK_URL=f"http://127.0.0.1:{hook.server_port}/")
server = subprocess.Popen(
    [sys.executable, "-c", f"from app import app; app.run(port={port}, threaded=True)"],
    cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{port}"
try:
    for _ in range(100):
        try:
            requests.get(base + "/health/live", timeout=1); break
        except requests.ConnectionError:
            time.sleep(0.2)
    bot = {"X-Forwarded-For": "203.0.113.9"}
    codes = [requests.get(base + "/", headers=bot).status_code for _ in range(1000)]
    other = requests.get(base + "/", headers={"X-Forwarded-For": "198.51.100.7"}).status_code
    health = requests.get(base + "/health/ready", headers=bot).status_code
    print(f"bot sent 1000 requests: {codes.count(200)} served, {codes.count(429)} blocked")
    print(f"another visitor during the flood: {other}")
    print(f"health check during the flood: {health}")

    os.rename(f"{tmp}/main.db", f"{tmp}/gone.db")   # simulate database loss
    broke = time.time()
    status = requests.get(base + "/health/ready").status_code
    for _ in range(100):
        if received: break
        time.sleep(0.05)
    print(f"database removed -> health check returned {status}")
    if received:
        print(f"alert received {received[0][0]-broke:.2f}s later: {received[0][1]!r}")
    else:
        print("NO ALERT")
    ok = codes.count(429) > 0 and other == 200 and health == 200 and bool(received)
finally:
    server.terminate(); server.wait(); hook.shutdown()
sys.exit(0 if ok else 1)
