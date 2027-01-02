"""Fire N signups at the same instant against a throwaway local server.

Usage: python scripts/signup_burst.py [N]
Uses temporary databases; your real data is not touched.
"""
import os, re, sqlite3, sys, threading, time
from collections import Counter
import requests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _servers import start, stop
from test_mail import verify_signup

N = int(sys.argv[1]) if len(sys.argv) > 1 else 100
WORKERS = int(os.environ.get("WORKERS", "1"))
servers, urls, tmp = start(WORKERS)

peak = [0]
def watch():
    while any(p.poll() is None for p in servers):
        total = 0
        for p in servers:
            try:
                for line in open(f"/proc/{p.pid}/status"):
                    if line.startswith("VmRSS"):
                        total += int(line.split()[1]) // 1024
            except OSError:
                pass
        peak[0] = max(peak[0], total)
        time.sleep(0.02)
threading.Thread(target=watch, daemon=True).start()

barrier = threading.Barrier(N)
results, times = Counter(), []
def signup(i):
    s = requests.Session()
    try:
        url = urls[i % WORKERS]
        headers = {"X-Forwarded-For": f"198.19.0.{i + 1}"}
        page = s.get(url + "/register", headers=headers, timeout=60).text
        token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page).group(1)
        email = f"burst{i}@example.com"
        barrier.wait()
        start = time.time()
        r = s.post(url + "/register", headers=headers, allow_redirects=False, timeout=60, data={
            "csrf_token": token, "first_name": "Burst", "last_name": f"User{i}",
            "email": email, "password": "BurstTest#123",
            "confirm_password": "BurstTest#123"})
        if r.status_code == 302:
            verified = verify_signup(s, url, email, headers=headers,
                                     otp_path=f"{tmp}/email-otp.jsonl")
            results[verified] += 1
        else:
            results[r.status_code] += 1
        times.append(time.time() - start)
    except Exception as e:
        results[type(e).__name__] += 1
        barrier.abort()
threads = [threading.Thread(target=signup, args=(i,)) for i in range(N)]
[t.start() for t in threads]; [t.join() for t in threads]

saved = sqlite3.connect(f"{tmp}/main.db").execute(
    "SELECT COUNT(*) FROM users WHERE email LIKE 'burst%'").fetchone()[0]
stop(servers)
times.sort()
errors = open(f"{tmp}/server.log").read().count("Traceback")
print(f"workers: {WORKERS}, CPUs: {os.cpu_count()}")
print(f"signups sent: {N}")
print(f"responses: {dict(results)}   (302 = success, 429 = rate limited)")
print(f"accounts saved: {saved}/{N}")
if times:
    print(f"wait: median {times[len(times)//2]:.2f}s, slowest {times[-1]:.2f}s")
print(f"all workers peak memory (sum of RSS): {peak[0]} MB")
print(f"server crashes/tracebacks: {errors}")
if errors:
    log_lines = open(f"{tmp}/server.log", errors="replace").read().splitlines()
    traceback_indexes = [i for i, line in enumerate(log_lines) if "Traceback" in line]
    for index in traceback_indexes[-3:]:
        print("--- server traceback context ---")
        print("\n".join(log_lines[max(0, index - 4):min(len(log_lines), index + 24)]))
sys.exit(0 if saved == N and not errors else 1)
