"""Long-running scheduler for the bounded organization-evidence rescan job.

This process is intended for a dedicated worker container, not a web request.
Each batch runs in a fresh Python subprocess so transient provider failures do
not poison later runs. The underlying batch command exits non-zero on UNKNOWN
or conflicting scan claims; the loop logs that failure and retries next cycle.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time


def positive_int(name: str, default: int, maximum: int) -> int:
    raw = os.environ.get(name, str(default)).strip()
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if not 1 <= value <= maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}")
    return value


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("RESCUEIQ_WORKER_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logger = logging.getLogger("rescueiq.evidence_worker_loop")
    interval = positive_int("RESCUEIQ_EVIDENCE_WORKER_INTERVAL_SECONDS", 86400, 604800)
    limit = positive_int("RESCUEIQ_EVIDENCE_WORKER_BATCH_LIMIT", 50, 500)
    stale_days = positive_int("RESCUEIQ_EVIDENCE_WORKER_STALE_DAYS", 30, 3650)

    while True:
        command = [
            sys.executable,
            "scripts/rescan_organization_evidence.py",
            "--limit", str(limit),
            "--stale-days", str(stale_days),
        ]
        try:
            result = subprocess.run(command, check=False)
            if result.returncode:
                logger.error("Evidence rescan batch failed with exit code %s", result.returncode)
            else:
                logger.info("Evidence rescan batch completed successfully")
        except OSError:
            logger.exception("Could not start evidence rescan batch")
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())
