import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app import app, limiter
from tests.test_security_basics import csrf_token

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


@pytest.fixture
def admin():
    limiter.reset()
    client = app.test_client()
    client.post("/login", data={
        "csrf_token": csrf_token(client, "/login"),
        "email": os.environ["RESCUEIQ_ADMIN_EMAIL"],
        "password": os.environ["RESCUEIQ_ADMIN_PASSWORD"]})
    return client, {"X-CSRFToken": csrf_token(client, "/drone-rescue")}


def deploy(client, headers, radius=500):
    r = client.post("/api/drone/mission", headers=headers, json={
        "title": "Realism test", "disaster": "Flood", "lat": 25.396, "lng": 68.3578, "radius_m": radius})
    assert r.status_code == 200
    return r.get_json()["mission"]


def meters(a, b, lat=25.396):
    return math.hypot((b[0] - a[0]) * 111320, (b[1] - a[1]) * 111320 * math.cos(math.radians(lat)))


def test_victims_are_random_inside_the_area_and_not_on_a_fixed_pattern(admin):
    client, headers = admin
    layouts = set()
    for _ in range(3):
        m = deploy(client, headers)
        pts = [(v["latitude"], v["longitude"]) for v in m["victims"]]
        assert len(pts) == 5
        assert all(meters((25.396, 68.3578), p) <= 500 * 0.9 + 1 for p in pts)
        assert all(meters(a, b) >= 69 for i, a in enumerate(pts) for b in pts[i + 1:])
        layouts.add(tuple(round(c, 5) for p in pts for c in p))
        client.post("/api/drone/complete", headers=headers, json={"mission_id": m["id"]})
    assert len(layouts) == 3


def test_battery_use_grows_with_distance_flown(admin):
    client, headers = admin
    m = deploy(client, headers)
    drone = m["drones"][0]
    near = (drone["latitude"] + 0.0002, drone["longitude"])
    far = (25.396 + 0.003, 68.3578)
    r1 = client.post("/api/drone/scan", headers=headers, json={
        "mission_id": m["id"], "drone_id": drone["id"], "lat": near[0], "lng": near[1]}).get_json()
    r2 = client.post("/api/drone/scan", headers=headers, json={
        "mission_id": m["id"], "drone_id": drone["id"], "lat": far[0], "lng": far[1]}).get_json()
    assert r1["battery_cost"] == 2
    assert r2["battery_cost"] > r1["battery_cost"]
    assert r2["battery"] == 100 - r1["battery_cost"] - r2["battery_cost"]


def test_coverage_is_the_scanned_share_of_the_area(admin):
    client, headers = admin
    m = deploy(client, headers, radius=300)
    d = m["drones"][0]
    r = client.post("/api/drone/scan", headers=headers, json={
        "mission_id": m["id"], "drone_id": d["id"], "lat": 25.396, "lng": 68.3578}).get_json()
    assert r["coverage"] == 9.0      # (90 m sensor / 300 m radius)^2 = 9 %


def test_landed_drone_cannot_scan_and_other_drone_still_can(admin):
    client, headers = admin
    m = deploy(client, headers)
    a, b = m["drones"]
    assert client.post("/api/drone/land", headers=headers, json={
        "mission_id": m["id"], "drone_id": a["id"]}).status_code == 200
    scan = lambda d: client.post("/api/drone/scan", headers=headers, json={
        "mission_id": m["id"], "drone_id": d["id"], "lat": 25.396, "lng": 68.3578})
    assert scan(a).status_code == 409
    assert scan(b).status_code == 200
    state = client.get("/api/drone/mission").get_json()["mission"]
    assert [d["status"] for d in state["drones"]][0] == "Landed"


def test_land_rejects_unknown_drone(admin):
    client, headers = admin
    m = deploy(client, headers)
    assert client.post("/api/drone/land", headers=headers, json={
        "mission_id": m["id"], "drone_id": 999999}).status_code == 404
    assert client.post("/api/drone/land", headers=headers, json={"mission_id": "x"}).status_code == 400


def run_node(script, *args, **env):
    return subprocess.run([NODE, str(ROOT / "tests" / "js" / script), *args], capture_output=True,
                          text=True, env=dict(os.environ, **env), timeout=120)


@needs_node
def test_flight_model_respects_physics_limits():
    r = run_node("drone_flight_test.js")
    assert r.returncode == 0, r.stdout + r.stderr


@needs_node
def test_every_sound_runs_without_errors():
    r = run_node("audio_smoke.js")
    assert r.returncode == 0, r.stdout + r.stderr


@needs_node
def test_scripts_have_valid_syntax():
    for js in ("drone.js", "drone_flight.js", "sim_audio.js", "simulation_3d.js"):
        r = subprocess.run([NODE, "--check", str(ROOT / "static" / "js" / js)], capture_output=True, text=True)
        assert r.returncode == 0, js + r.stderr


@needs_node
def test_full_auto_search_mission_in_the_real_ui_script():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "drone_ui_sim.py")], capture_output=True,
                       text=True, timeout=200, cwd=ROOT, env=dict(os.environ, RADIUS="300"))
    assert r.returncode == 0, r.stdout[-2500:] + r.stderr[-1500:]
