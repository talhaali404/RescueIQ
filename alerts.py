"""Instant error alerts to Telegram, Slack or Discord.

Configure either (in .env):
  RESCUEIQ_ALERT_TELEGRAM_TOKEN=...  and  RESCUEIQ_ALERT_TELEGRAM_CHAT_ID=...
or
  RESCUEIQ_ALERT_WEBHOOK_URL=https://...   (Slack or Discord incoming webhook)

Test your setup:  python alerts.py
"""
import json
import logging
import os
import threading
import time
import urllib.request
from urllib.parse import urlsplit

COOLDOWN_SECONDS = 300
_last_sent = {}
_lock = threading.Lock()


def _target(text):
    token = os.environ.get("RESCUEIQ_ALERT_TELEGRAM_TOKEN", "").strip()
    chat = os.environ.get("RESCUEIQ_ALERT_TELEGRAM_CHAT_ID", "").strip()
    if token and chat:
        return (f"https://api.telegram.org/bot{token}/sendMessage",
                {"chat_id": chat, "text": text})
    url = os.environ.get("RESCUEIQ_ALERT_WEBHOOK_URL", "").strip()
    if url:
        try:
            parsed = urlsplit(url)
            _ = parsed.port
            local_test_webhook = (
                parsed.scheme == "http"
                and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
                and os.environ.get("RESCUEIQ_ENV", "").strip().lower() in {"development", "test"}
            )
            if ((parsed.scheme != "https" and not local_test_webhook)
                    or not parsed.hostname or parsed.username or parsed.password
                    or parsed.fragment):
                logging.getLogger("rescueiq.alerts").error(
                    "Alert webhook must use HTTPS (HTTP is allowed only for loopback development tests)")
                return None
        except ValueError:
            logging.getLogger("rescueiq.alerts").error(
                "Alert webhook URL is invalid")
            return None
        return url, {"text": text, "content": text}
    return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        # Do not forward webhook payloads or signed Telegram URLs to redirect targets.
        return None


_ALERT_OPENER = urllib.request.build_opener(_NoRedirect)


def _post(url, payload):
    try:
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "User-Agent": "RescueIQ-alerts"})
        with _ALERT_OPENER.open(req, timeout=5):
            return True
    except Exception as exc:  # never log the URL: it contains a secret
        logging.getLogger("rescueiq.alerts").warning(
            "Alert delivery failed: %s", type(exc).__name__)
        return False


def _post_and_release_on_failure(url, payload, key, sent_at):
    """Allow a failed delivery to retry instead of consuming its cooldown."""
    if _post(url, payload):
        return True
    with _lock:
        if _last_sent.get(key) == sent_at:
            _last_sent.pop(key, None)
    return False


def send_alert(text, key=None, wait=False):
    """Send once per key per cooldown; failed delivery does not consume it."""
    target = _target(text)
    if target is None:
        return False
    now = time.monotonic()
    with _lock:
        key = key or text
        if key in _last_sent and now - _last_sent[key] < COOLDOWN_SECONDS:
            return False
        _last_sent[key] = now
    if wait:
        return _post_and_release_on_failure(*target, key, now)
    threading.Thread(
        target=_post_and_release_on_failure,
        args=(*target, key, now),
        daemon=True,
    ).start()
    return True


class AlertHandler(logging.Handler):
    def emit(self, record):
        # Use the unformatted message so user data is not sent to chat apps.
        error = record.exc_info[0].__name__ if record.exc_info else ""
        where = f"{record.module}:{record.lineno}"
        template = str(record.msg).split(" [")[0][:200]
        send_alert(f"RescueIQ ERROR at {where} {error}\n{template}",
                   key=f"{where}:{error}")


def install_alerts(app):
    app.logger.addHandler(AlertHandler(level=logging.ERROR))


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    ok = send_alert("RescueIQ test alert: alerts are working.", wait=True)
    print("sent" if ok else "NOT sent: check the alert variables in .env")
    raise SystemExit(0 if ok else 1)
