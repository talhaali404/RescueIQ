"""Long-running scheduler for the bounded organization-evidence rescan job.

This process is intended for a dedicated worker container, not a web request.
Each batch runs in a fresh Python subprocess so transient provider failures do
not poison later runs. The underlying batch command exits non-zero on UNKNOWN
or conflicting scan claims; the loop logs that failure and retries next cycle.

SIGTERM/SIGINT stop future batches and interrupt the idle wait. An active batch
is allowed to finish so its evidence scan claims can be released normally.
"""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading


def positive_int(name: str, default: int, maximum: int, minimum: int = 1) -> int:
    raw = os.environ.get(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def main() -> int:
    requested_level = os.environ.get("RESCUEIQ_WORKER_LOG_LEVEL", "INFO").strip().upper()
    level = getattr(logging, requested_level, logging.INFO)
    if not isinstance(level, int):
        level = logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logger = logging.getLogger("rescueiq.evidence_worker_loop")
    interval = positive_int("RESCUEIQ_EVIDENCE_WORKER_INTERVAL_SECONDS", 86400, 604800)
    limit = positive_int("RESCUEIQ_EVIDENCE_WORKER_BATCH_LIMIT", 50, 500)
    stale_days = positive_int("RESCUEIQ_EVIDENCE_WORKER_STALE_DAYS", 30, 3650, minimum=0)
    retry_interval = positive_int("RESCUEIQ_EVIDENCE_WORKER_RETRY_SECONDS", 300, 3600, minimum=30)
    stopping = threading.Event()

    def request_stop(signum, _frame):
        logger.info("Received signal %s; stopping after the active batch", signum)
        stopping.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    command = [
        sys.executable,
        "scripts/rescan_organization_evidence.py",
        "--limit", str(limit),
        "--stale-days", str(stale_days),
    ]
    while not stopping.is_set():
        wait_seconds = interval
        try:
            result = subprocess.run(command, check=False)
            if result.returncode:
                logger.error("Evidence rescan batch failed with exit code %s; retrying in %s seconds",
                             result.returncode, retry_interval)
                wait_seconds = retry_interval
            else:
                logger.info("Evidence rescan batch completed successfully")
        except OSError:
            logger.exception("Could not start evidence rescan batch; retrying in %s seconds",
                             retry_interval)
            wait_seconds = retry_interval
        if not stopping.is_set():
            stopping.wait(wait_seconds)

    logger.info("Evidence worker stopped cleanly")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
