"""Break the database under 2 live workers, restore it, check recovery."""
import os, re, sqlite3, sys, threading, time
import requests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _servers import start, stop
from test_mail import verify_signup

procs, urls, tmp = start(2)
db, failed = f"{tmp}/main.db", []

def check(name, ok, detail=""):
    print(("PASS" if ok else "FAIL"), name, detail)
    if not ok:
        failed.append(name)

def ready():
    return [requests.get(u + "/health/ready", timeout=40).status_code for u in urls]

def signup(i):
    s = requests.Session()
    headers = {"X-Forwarded-For": f"198.20.0.{i + 1}"}
    page = s.get(urls[0] + "/register", headers=headers, timeout=40).text
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    email = f"r{i}@example.com"
    t = time.time()
    r = s.post(urls[1] + "/register", headers=headers, allow_redirects=False, timeout=60, data={
        "csrf_token": token, "first_name": "Recovery", "last_name": str(i),
        "email": email, "password": "Recovery#123",
        "confirm_password": "Recovery#123"})
    if r.status_code == 302:
        r_status = verify_signup(s, urls[1], email, headers=headers,
                                 otp_path=f"{tmp}/email-otp.jsonl")
    else:
        r_status = r.status_code
    return r_status, time.time() - t

def locked(seconds, i):
    con = sqlite3.connect(db, check_same_thread=False)
    con.execute("BEGIN EXCLUSIVE")
    timer = threading.Timer(seconds, con.close)
    timer.start()
    result = signup(i)
    timer.join()
    return result

try:
    check("healthy at start", ready() == [200, 200])
    code, took = locked(5, 1)
    check("5s database lock: signup waits then succeeds", code == 302, f"{code} {took:.1f}s")
    code, took = locked(20, 2)
    check("20s database lock: signup fails cleanly", code == 500, f"{code} {took:.1f}s")
    check("after lock: signup works, no restart", signup(3)[0] == 302)

    os.rename(db, db + ".away")
    check("database missing: both workers report 503", ready() == [503, 503])
    os.replace(db + ".away", db)
    check("file restored: both workers ready", ready() == [200, 200])

    good = open(db, "rb").read()
    open(db, "wb").write(b"garbage" * 1000)
    check("database corrupted: both workers report 503", ready() == [503, 503])
    open(db, "wb").write(good)
    check("restored from copy: both workers ready", ready() == [200, 200])
    check("signup after all recoveries", signup(4)[0] == 302)
    rows = sqlite3.connect(db).execute(
        "SELECT email FROM users WHERE email LIKE 'r%@example.com' ORDER BY email").fetchall()
    check("saved accounts are exactly the successful ones",
          [r[0] for r in rows] == ["r1@example.com", "r3@example.com", "r4@example.com"])
    check("all workers still running", all(p.poll() is None for p in procs))
finally:
    stop(procs)
sys.exit(1 if failed else 0)
