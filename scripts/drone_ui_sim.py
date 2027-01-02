"""Log in to a throwaway server and run tests/js/drone_ui_sim.js against it."""
import os, re, subprocess, sys
import requests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _servers import ROOT, start, stop

procs, urls, tmp = start(1, RESCUEIQ_DEMO_MODE="0",\n                         RESCUEIQ_ADMIN_EMAIL="admin@rescueiq.test",\n                         RESCUEIQ_ADMIN_PASSWORD="Drone-UI-Test-Password-123!")
try:
    s = requests.Session()
    page = s.get(urls[0] + "/login").text
    tok = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page).group(1)
    r = s.post(urls[0] + "/login", allow_redirects=False,
               data={"csrf_token": tok, "email": "admin@rescueiq.test",\n                     "password": "Drone-UI-Test-Password-123!"})
    assert r.status_code == 302, f"login failed: {r.status_code}"
    html = s.get(urls[0] + "/drone-rescue").text
    csrf = re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)
    cookie = "; ".join(f"{k}={v}" for k, v in s.cookies.items())
    env = dict(os.environ, BASE_URL=urls[0], COOKIE=cookie, CSRF=csrf,
               RADIUS=os.environ.get("RADIUS", "300"))
    p = subprocess.run(["node", os.path.join(ROOT, "tests/js/drone_ui_sim.js")], env=env, text=True)
    sys.exit(p.returncode)
finally:
    stop(procs)
