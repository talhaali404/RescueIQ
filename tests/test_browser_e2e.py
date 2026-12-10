"""End-to-end browser smoke test for the RescueIQ Flask application.

Runs against an isolated temporary SQLite database; it never touches the
developer's local or production database.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import requests

# Keep the regular Python-only suite independent from the optional browser
# dependency. The dedicated browser workflow installs Playwright explicitly.
sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:5000"


@pytest.fixture(scope="module")
def live_app(tmp_path_factory):
    work_dir = tmp_path_factory.mktemp("rescueiq-browser")
    db_path = work_dir / "rescueiq-e2e.db"
    log_path = work_dir / "flask.log"

    env = os.environ.copy()
    env.update({
        "RESCUEIQ_DB_PATH": str(db_path),
        "SECRET_KEY": "ci-only-browser-test-secret",
        "GEMINI_API_KEY": "",
        "FLASK_ENV": "production",
    })

    with log_path.open("w", encoding="utf-8") as log_file:
        process = subprocess.Popen(
            [sys.executable, "app.py"],
            cwd=ROOT,
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )

        try:
            deadline = time.monotonic() + 35
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    break
                try:
                    response = requests.get(BASE_URL, timeout=1)
                    if response.status_code == 200:
                        break
                except requests.RequestException:
                    time.sleep(0.5)
            else:
                raise RuntimeError("RescueIQ did not start within 35 seconds.")

            if process.poll() is not None:
                raise RuntimeError(
                    "RescueIQ exited during startup. Flask log:\n"
                    + log_path.read_text(encoding="utf-8")
                )

            yield BASE_URL
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def test_core_user_journey_in_real_browser(live_app):
    """Homepage -> login -> admin dashboard -> submit a test incident."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(
            geolocation={"latitude": 25.3960, "longitude": 68.3578},
            permissions=["geolocation"],
        )

        try:
            response = page.goto(live_app, wait_until="domcontentloaded")
            assert response is not None and response.status == 200
            assert "RescueIQ" in page.title()
            assert page.get_by_role("link", name="Sign in").is_visible()

            page.get_by_role("link", name="Sign in").click()
            page.get_by_label("Email address").fill("admin@rescueiq.local")
            page.get_by_label("Password").fill("RescueIQ@123")
            page.get_by_role("button", name="Sign in").click()
            page.wait_for_url("**/dashboard")

            assert page.get_by_role("heading", name="Incident overview.").is_visible()
            assert page.locator("#incident-map").is_visible()
            assert page.locator("#statusChart").is_visible()

            api_response = page.request.get(f"{live_app}/api/dashboard-data")
            assert api_response.status == 200
            dashboard_data = api_response.json()
            assert "stats" in dashboard_data
            assert "incidents" in dashboard_data

            page.get_by_role("link", name="Report Incident").click()
            assert page.get_by_role("heading", name="Report an emergency.").is_visible()

            page.get_by_label("INCIDENT TITLE *").fill(
                "Automated browser test incident"
            )
            page.locator("#category").select_option("Fire")
            page.get_by_label("WHAT HAPPENED? *").fill(
                "A fire is burning in a kitchen and smoke is spreading."
            )
            page.get_by_label("LOCATION / AREA *").fill(
                "Automated test location, Hyderabad"
            )
            page.locator("#latitude").fill("25.3960")
            page.locator("#longitude").fill("68.3578")
            page.get_by_role("button", name="Analyze & submit report").click()
            page.wait_for_url("**/my-reports")

            assert page.get_by_text(
                "Automated browser test incident", exact=True
            ).is_visible()
            assert page.get_by_text("Fire", exact=True).first.is_visible()
        finally:
            browser.close()
