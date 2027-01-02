"""Take screenshots + a video of the drone page and every 3D disaster scenario.

Needs Playwright + Chromium and internet (map tiles). Output: reports/visuals/
Run in CI via .github/workflows/visual-capture.yml, or locally:
    python -m playwright install chromium && python scripts/capture_visuals.py
"""
import os, sys, time
from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _servers import ROOT, start, stop

OUT = os.path.join(ROOT, "reports", "visuals")
os.makedirs(OUT, exist_ok=True)
procs, urls, _ = start(1, RESCUEIQ_DEMO_MODE="0",
                      RESCUEIQ_ADMIN_EMAIL="visual-capture@rescueiq.test",
                      RESCUEIQ_ADMIN_PASSWORD="Visual-Capture-Test-Password-123!")
base = urls[0]
problems = []

def shot(page, name):
    page.screenshot(path=os.path.join(OUT, name + ".png"))
    print("saved", name, flush=True)

try:
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader",
                                          "--ignore-gpu-blocklist", "--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                  record_video_dir=OUT, record_video_size={"width": 1280, "height": 800})
        page = ctx.new_page()
        page.on("pageerror", lambda e: problems.append("pageerror: " + str(e)))
        page.on("requestfailed", lambda req: problems.append(
            "requestfailed: " + req.url
        ) if req.url.startswith(base) else None)
        page.on("response", lambda response: problems.append(
            "HTTP " + str(response.status) + ": " + response.url
        ) if response.url.startswith(base) and response.status >= 500 else None)
        page.on("console", lambda m: problems.append("console: " + m.text)
                if m.type == "error" and "Failed to load resource:" not in m.text else None)

        page.goto(base + "/login")
        page.locator('input[name="email"]').fill("visual-capture@rescueiq.test")
        page.locator('input[name="password"]').fill("Visual-Capture-Test-Password-123!")
        page.locator(".auth-form button").click()
        page.wait_for_load_state("networkidle")

        # ---- drone mission ----
        page.goto(base + "/drone-rescue")
        page.wait_for_selector("#droneMap.leaflet-container")
        page.select_option("#simSpeed", "4")
        page.click("#deployBtn")
        page.wait_for_timeout(6000); shot(page, "drone_01_takeoff")
        page.click("#autoBtn")
        for i in range(2, 8):
            page.wait_for_timeout(8000); shot(page, f"drone_{i:02d}_search")
        # Let the simulated mission finish itself before navigating away.
        # Navigating while its completion POST is in flight cancels the request.
        page.locator("#message").get_by_text("Auto search complete", exact=False).wait_for(timeout=180000)

        # ---- 3D disaster scenarios ----
        page.goto(base + "/simulation-3d")
        page.wait_for_selector("#rescueiq-terrain-map")
        page.wait_for_timeout(8000)
        for scenario in ["accident", "fire", "earthquake", "landslide", "collapse", "security"]:
            page.select_option("#sim-scenario", scenario)
            page.click("#sim-run-scenario")
            page.wait_for_timeout(4500); shot(page, f"scene_{scenario}_a")
            page.wait_for_timeout(4500); shot(page, f"scene_{scenario}_b")
            page.click("#sim-run-scenario")      # stop it
            page.wait_for_timeout(800)
        page.select_option("#sim-scenario", "flood")
        page.click("#sim-run-flood")
        page.wait_for_timeout(9000); shot(page, "scene_flood")

        ctx.close()     # flushes the video
        browser.close()
finally:
    stop(procs)
    open(os.path.join(OUT, "browser_errors.txt"), "w").write("\n".join(problems) or "none")
print("browser errors:", len(problems))
if problems:
    print("\n".join(problems), file=sys.stderr)
    raise SystemExit(1)
