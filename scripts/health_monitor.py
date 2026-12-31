"""External HTTP health monitor for RescueIQ web and realtime services.

Run once from a separate monitoring host on a systemd timer. Alerts are sent
only on state transitions; a failed alert is retried on the next timer run.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from alerts import send_alert  # noqa: E402

LOG = logging.getLogger("rescueiq.health_monitor")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


_OPENER = build_opener(_NoRedirect)


def _origin(value: str, name: str) -> str:
    parsed = urlsplit(value.strip())
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"{name} contains an invalid port.") from exc
    canonical = f"https://{parsed.netloc}"
    if (parsed.scheme != "https" or not parsed.hostname or parsed.path
            or parsed.query or parsed.fragment or parsed.username or parsed.password
            or value.strip() != canonical):
        raise ValueError(f"{name} must be a canonical HTTPS origin without path, query or credentials.")
    return canonical


def _probe(url: str, timeout: int) -> tuple[bool, str]:
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "RescueIQ-Health-Monitor"},
    )
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            status = int(response.status)
        if 200 <= status < 300:
            return True, f"HTTP {status}"
        return False, f"HTTP {status}"
    except HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except (OSError, URLError, TimeoutError) as exc:
        return False, type(exc).__name__


def _load_state(path: Path) -> dict[str, bool]:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
            return {}
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            return {}
        return {key: status for key, status in value.items()
                if isinstance(key, str) and isinstance(status, bool)}
    except (OSError, ValueError, TypeError):
        return {}


def _save_state(path: Path, state: dict[str, bool]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.parent.is_symlink() or path.is_symlink():
        raise RuntimeError("Health monitor state path must not contain a symlink.")
    if os.name == "posix":
        os.chmod(path.parent, 0o700)
    fd, temporary = tempfile.mkstemp(prefix=".rescueiq-monitor-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == "posix":
            os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def main() -> int:
    base = _origin(os.environ.get("RESCUEIQ_MONITOR_BASE_URL", ""), "RESCUEIQ_MONITOR_BASE_URL")
    raw_timeout = os.environ.get("RESCUEIQ_MONITOR_TIMEOUT_SECONDS", "5").strip() or "5"
    if not raw_timeout.isascii() or not raw_timeout.isdecimal() or not 1 <= int(raw_timeout) <= 30:
        raise ValueError("RESCUEIQ_MONITOR_TIMEOUT_SECONDS must be between 1 and 30.")
    timeout = int(raw_timeout)

    checks = {
        "web liveness": base + "/health/live",
        "web readiness (database and Redis)": base + "/health/ready",
        "evidence scanner and signature freshness": base + "/health/evidence",
        "escalation worker": base + "/health/worker",
    }
    gateway = os.environ.get("RESCUEIQ_MONITOR_GATEWAY_BASE_URL", "").strip()
    if gateway:
        checks["realtime gateway readiness"] = (
            _origin(gateway, "RESCUEIQ_MONITOR_GATEWAY_BASE_URL") + "/health/ready"
        )

    state_path = Path(os.environ.get(
        "RESCUEIQ_MONITOR_STATE_FILE", "/var/lib/rescueiq-monitor/status.json"
    )).expanduser()
    previous = _load_state(state_path)
    current = dict(previous)
    failed = False

    for name, url in checks.items():
        healthy, detail = _probe(url, timeout)
        LOG.info("%s: %s (%s)", name, "healthy" if healthy else "unhealthy", detail)
        failed = failed or not healthy
        old = previous.get(name)
        if old is None and healthy:
            current[name] = True
            continue
        if old is healthy:
            current[name] = healthy
            continue

        state = "RECOVERED" if healthy else "UNHEALTHY"
        message = f"RescueIQ monitor: {name} is {state} ({detail})."
        if send_alert(message, key=f"health-monitor:{name}:{state}", wait=True):
            current[name] = healthy
        else:
            LOG.error("Could not deliver %s alert for %s; it will be retried.", state, name)

    _save_state(state_path, current)
    return 1 if failed else 0


if __name__ == "__main__":
    logging.basicConfig(
        level=os.environ.get("RESCUEIQ_MONITOR_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    try:
        raise SystemExit(main())
    except Exception as exc:
        LOG.exception("Health monitor could not complete: %s", type(exc).__name__)
        raise SystemExit(2)
