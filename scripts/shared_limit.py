"""Is one request limit shared by all workers?

Usage: python scripts/shared_limit.py redis://localhost:6379/0   (or memory://)
'unreachable' behaviour: point it at a closed port.
"""
import os, sys
import requests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _servers import start, stop

storage = sys.argv[1]
if storage.startswith("redis"):
    from redis import Redis
    try:
        Redis.from_url(storage, socket_connect_timeout=1).flushdb()  # test DB only
    except Exception as exc:
        print("Redis not reachable:", type(exc).__name__)
procs, urls, _ = start(4, RESCUEIQ_RATE_LIMIT_STORAGE_URI=storage,
                       RESCUEIQ_GLOBAL_RATE_LIMIT="100 per hour")
try:
    codes = [requests.get(urls[i % 4] + "/", timeout=20).status_code for i in range(600)]
finally:
    stop(procs)
served, blocked = codes.count(200), codes.count(429)
print(f"storage={storage.split(':')[0]} workers=4 limit=100 sent=600 "
      f"served={served} blocked={blocked} other={600 - served - blocked}")
sys.exit(0 if served == 100 and blocked == 500 else 1)
