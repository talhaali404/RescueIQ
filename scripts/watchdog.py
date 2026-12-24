"""Alert when the whole site is down. Run this on a DIFFERENT machine.

Usage: python scripts/watchdog.py https://your-site.example
"""
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from alerts import send_alert

url = sys.argv[1].rstrip("/") + "/health/ready"
interval = float(os.environ.get("WATCHDOG_INTERVAL", "15"))
failures, down = 0, False
while True:
    try:
        urllib.request.urlopen(url, timeout=10).close()
        if down:
            send_alert("RescueIQ is back UP.", key=f"up{time.time()}", wait=True)
        failures, down = 0, False
    except Exception as exc:
        failures += 1
        if failures >= 2 and not down:  # two misses avoids one-off blips
            down = True
            send_alert(f"RescueIQ is DOWN ({type(exc).__name__}).",
                       key=f"down{time.time()}", wait=True)
    time.sleep(interval)
