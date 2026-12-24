"""Run every check, save logs and an honest summary. PASS / FAIL / NOT RUN.

Usage: python scripts/run_report.py OUTPUT_DIR [APP_ROOT]
APP_ROOT points at an older checkout to produce the "before" report.
"""
import os, subprocess, sys

here = os.path.dirname(os.path.abspath(__file__))
out = os.path.abspath(sys.argv[1])
root = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.dirname(here)
os.makedirs(out, exist_ok=True)
redis = os.environ.get("RESCUEIQ_TEST_REDIS_URL", "")
py = sys.executable
script = lambda name, *a: [py, os.path.join(here, name), *a]

steps = [("tests", [py, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
                    "--ignore=tests/e2e", f"--junitxml={out}/tests.xml"], {})]
for w in (1, 2, 4):
    for run in (1, 2, 3):
        steps.append((f"signup_100_workers{w}_run{run}",
                      script("signup_burst.py"), {"WORKERS": str(w)}))
steps += [
    ("drone_ui_full_mission", script("drone_ui_sim.py"), {"RADIUS": "300"}),
    ("db_failure_recovery", script("db_recovery.py"), {}),
    ("bot_flood_and_local_alert", script("prove_protection.py"), {}),
    ("redis_shared_limit", script("shared_limit.py", redis) if redis else
     "set RESCUEIQ_TEST_REDIS_URL", {}),
    ("real_alert_delivery", "NOT RUN: real external alert delivery is disabled in CI", {}),
]
rows = []
for name, cmd, extra in steps:
    if isinstance(cmd, str):
        status, text = "NOT RUN", cmd
    else:
        try:
            p = subprocess.run(cmd, cwd=root, capture_output=True, text=True,
                               timeout=240, env=dict(os.environ, APP_ROOT=root, **extra))
            status, text = "PASS" if p.returncode == 0 else "FAIL", p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            status, text = "FAIL", "timed out after 240s"
    open(f"{out}/{name}.log", "w").write(text)
    keep = [l for l in text.splitlines() if l.startswith(
        ("wait:", "accounts saved", "all workers peak", "server peak", "storage=",
         "FAIL", "SKIPPED")) or " passed" in l or " failed" in l]
    rows.append(f"## {name}: {status}\n" + "\n".join(keep[:12] or [text[-300:]]))
    print(name, status, flush=True)
open(f"{out}/summary.md", "w").write("\n\n".join(rows) + "\n")
sys.exit(1 if any(": FAIL" in r for r in rows) else 0)
