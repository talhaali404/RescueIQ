"""Browser smoke and core workflow tests for the local RescueIQ Flask app.

This suite uses isolated temporary SQLite databases and explicitly provisioned test-only accounts.
It never touches a developer's local database or external AI provider.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from scripts.test_mail import verification_code

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")
sync_playwright = playwright_api.sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BASE_URL = "http://127.0.0.1:5000"


@pytest.fixture(scope="module")
def running_app(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("rescueiq-browser-e2e")
    env = os.environ.copy()
    env.update({
        "RESCUEIQ_ENV": "development",
        "RESCUEIQ_DEMO_MODE": "0",
        "RESCUEIQ_ADMIN_EMAIL": "admin@rescueiq.test",
        "RESCUEIQ_ADMIN_PASSWORD": "Browser-E2E-Admin-Password-123!",
        "SECRET_KEY": "browser-e2e-only-secret-key-not-for-production",
        "FLASK_DEBUG": "0",
        "RESCUEIQ_DB_PATH": str(data_dir / "rescueiq.db"),
        "RESCUEIQ_BUTTERFLY_DB_PATH": str(data_dir / "butterfly.db"),
        "RESCUEIQ_DRONE_DB_PATH": str(data_dir / "drone.db"),
        "RESCUEIQ_RATE_LIMIT_STORAGE_URI": "memory://",
        "RESCUEIQ_TEST_EMAIL_OTP_FILE": str(data_dir / "email-otp.jsonl"),
    })
    env.pop("RESCUEIQ_DATABASE_URL", None)
    env.pop("GEMINI_API_KEY", None)
    env.pop("OPENAI_API_KEY", None)

    process = subprocess.Popen(
        [sys.executable, "app.py"],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ready = False
        for _ in range(90):
            if process.poll() is not None:
                raise RuntimeError("RescueIQ server exited before becoming ready.")
            try:
                with urllib.request.urlopen(BASE_URL + "/health/ready", timeout=1) as response:
                    if response.status == 200:
                        ready = True
                        break
            except (urllib.error.URLError, TimeoutError, OSError):
                time.sleep(0.5)
        if not ready:
            raise RuntimeError("RescueIQ server did not become ready within 45 seconds.")
        yield BASE_URL, data_dir
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def _json_fetch(page, path, payload):
    return page.evaluate(
        """async ({path, payload}) => {
          const token = document.querySelector('meta[name="csrf-token"]')?.content || '';
          const response = await fetch(path, {
            method: 'POST',
            headers: {'Content-Type': 'application/json', 'X-CSRFToken': token},
            body: JSON.stringify(payload)
          });
          return {status: response.status, body: await response.json()};
        }""",
        {"path": path, "payload": payload},
    )


def test_browser_public_admin_citizen_and_simulation_workflows(running_app):
    base_url, data_dir = running_app
    with sync_playwright() as playwright:
        launch_options = {"headless": True, "args": ["--no-sandbox"]}
        installed_chromium = os.environ.get("RESCUEIQ_E2E_CHROMIUM_EXECUTABLE")
        if installed_chromium:
            launch_options["executable_path"] = installed_chromium
        browser = playwright.chromium.launch(**launch_options)
        context = browser.new_context()
        page = context.new_page()

        # Public pages and legal information must all render.
        for path in ("/", "/login", "/register", "/about", "/privacy",
                     "/terms", "/disclaimer", "/contact"):
            response = page.goto(base_url + path, wait_until="domcontentloaded")
            assert response is not None and response.status == 200, path

        # Sign in with the isolated demo administrator.
        page.goto(base_url + "/login", wait_until="domcontentloaded")
        page.locator('input[name="email"]').fill("admin@rescueiq.test")
        page.locator('input[name="password"]').fill("Browser-E2E-Admin-Password-123!")
        page.locator(".auth-form button").click()
        page.wait_for_url("**/dashboard")
        assert page.locator("#rescueiq-ai-launch").is_visible()

        # Every major authenticated/admin screen must render successfully.
        admin_pages = (
            "/dashboard", "/report", "/profile", "/notifications",
            "/admin/teams", "/admin/users", "/admin/analytics",
            "/admin/audit", "/network", "/simulation-3d", "/drone-rescue",
            "/butterfly-effect",
        )
        for path in admin_pages:
            response = page.goto(base_url + path, wait_until="domcontentloaded")
            assert response is not None and response.status == 200, path

        # The network's new controls are desktop-only; existing mobile layout stays intact.
        page.goto(base_url + "/network", wait_until="domcontentloaded")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.locator("#routeIncidentId").is_visible() is False
        assert page.locator("#adminDispatchForm").is_visible() is False
        page.set_viewport_size({"width": 1280, "height": 720})
        assert page.locator("#routeIncidentId").is_visible()
        assert page.locator("#adminDispatchForm").is_visible()

        # Consent wording must identify the actual cloud AI providers.
        page.goto(base_url + "/report", wait_until="domcontentloaded")
        assert page.get_by_text("Google Gemini", exact=False).count() > 0
        assert page.get_by_text("legacy OpenAI provider", exact=False).count() > 0

        page.goto(base_url + "/profile", wait_until="domcontentloaded")
        assert page.get_by_text("Google Gemini", exact=False).count() > 0

        # 3D workspace controls and scenario selector are present.
        page.set_viewport_size({"width": 1270, "height": 534})
        page.goto(base_url + "/simulation-3d", wait_until="domcontentloaded")
        assert page.locator("#rescueiq-terrain-map").is_visible()
        page.wait_for_selector("#rescueiq-terrain-map canvas.maplibregl-canvas", timeout=20000)
        assert page.locator("#sim-scenario option").count() >= 7
        assert page.locator("#sim-load-area").is_visible()
        assert page.get_by_role("heading", name="Data limitations").is_visible()
        assert page.get_by_role("heading", name="Next development").count() == 0
        limitations = page.locator(".sim-rightbar .sim-panel").last
        limitations.scroll_into_view_if_needed()
        launcher_box = page.locator("#rescueiq-ai-launch").bounding_box()
        limitations_box = limitations.bounding_box()
        assert launcher_box is not None and limitations_box is not None
        assert (
            launcher_box["x"] + launcher_box["width"] <= limitations_box["x"]
            or limitations_box["x"] + limitations_box["width"] <= launcher_box["x"]
            or launcher_box["y"] + launcher_box["height"] <= limitations_box["y"]
            or limitations_box["y"] + limitations_box["height"] <= launcher_box["y"]
        ), "The floating assistant must not cover the 3D page's data limitations panel."
        page.set_viewport_size({"width": 1280, "height": 720})

        # Butterfly scenario generation and comparison work through the real browser session.
        page.goto(base_url + "/butterfly-effect", wait_until="domcontentloaded")
        assert page.title() == "Disaster Butterfly Effect | RescueIQ"
        analysis = _json_fetch(page, "/api/butterfly/analyze", {"scenario": "Flood"})
        assert analysis["status"] == 200
        assert analysis["body"]["success"] is True
        assert len(analysis["body"]["events"]) >= 3
        comparison = _json_fetch(
            page, "/api/butterfly/compare",
            {"scenario_a": "Flood", "scenario_b": "Earthquake"},
        )
        assert comparison["status"] == 200
        assert comparison["body"]["success"] is True
        page.locator("#scenario").select_option("Flood")
        page.locator("#analyzeBtn").click()
        page.locator("#results").wait_for(state="visible")

        # Drone mission, waypoint scan and mission completion are exercised end-to-end.
        page.goto(base_url + "/drone-rescue", wait_until="domcontentloaded")
        page.wait_for_selector("#droneMap.leaflet-container", timeout=15000)
        assert page.locator("#deployBtn").is_visible()
        mission_result = _json_fetch(page, "/api/drone/mission", {
            "title": "Browser E2E mission",
            "disaster": "Building Collapse",
            "lat": 25.3960,
            "lng": 68.3578,
            "radius_m": 500,
        })
        assert mission_result["status"] == 200
        mission = mission_result["body"]["mission"]
        assert len(mission["drones"]) == 2
        drone = mission["drones"][0]
        scan_lat = 25.3960 + (500 * 0.45) / 111320
        scan = _json_fetch(page, "/api/drone/scan", {
            "mission_id": mission["id"],
            "drone_id": drone["id"],
            "lat": scan_lat,
            "lng": 68.3578,
        })
        assert scan["status"] == 200
        assert scan["body"]["success"] is True
        complete = _json_fetch(page, "/api/drone/complete", {
            "mission_id": mission["id"],
        })
        assert complete["status"] == 200
        assert complete["body"]["mission"]["status"] == "Completed"

        # Citizen registration, login and report submission.
        page.locator(".nav-logout-form button").click()
        page.wait_for_url(base_url + "/")
        page.goto(base_url + "/register", wait_until="domcontentloaded")
        page.locator('input[name="first_name"]').fill("Browser")
        page.locator('input[name="last_name"]').fill("Test Citizen")
        page.locator('input[name="email"]').fill("browser-e2e@example.test")
        page.locator('input[name="password"]').fill("Browser-E2E-Password-123!")
        page.locator('input[name="confirm_password"]').fill("Browser-E2E-Password-123!")
        page.locator(".auth-form button").click()
        page.wait_for_url("**/verify-email**")
        otp = verification_code(str(data_dir / "email-otp.jsonl"), "browser-e2e@example.test")
        page.locator('input[name="code"]').fill(otp)
        page.locator("#verify-otp-button").click()
        page.wait_for_url("**/login")

        page.locator('input[name="email"]').fill("browser-e2e@example.test")
        page.locator('input[name="password"]').fill("Browser-E2E-Password-123!")
        page.locator(".auth-form button").click()
        page.wait_for_url("**/dashboard")

        page.goto(base_url + "/report", wait_until="domcontentloaded")
        assert page.locator('input[name="cloud_ai_consent"]').is_checked() is False
        page.locator('input[name="title"]').fill("Browser E2E fire report")
        page.locator('textarea[name="description"]').fill(
            "A fire is burning in a shop and thick smoke is visible."
        )
        page.locator('input[name="location"]').fill("Browser Test Street")
        page.locator('select[name="category"]').select_option("Fire")
        page.locator(".intake-panel button[type='submit']").click()
        page.wait_for_url("**/my-reports")
        assert page.get_by_text("Browser E2E fire report", exact=False).is_visible()

        # Citizen accounts cannot open admin-only simulation pages.
        response = page.goto(base_url + "/simulation-3d", wait_until="domcontentloaded")
        assert response is not None
        assert page.url.endswith("/dashboard")

        browser.close()
