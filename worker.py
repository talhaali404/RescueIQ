"""Standalone RescueIQ escalation worker.

Run one worker for a SQLite deployment. PostgreSQL deployments may run more
than one worker because due incidents are claimed with row-level locking.
The web application must be served separately through a production WSGI server.
"""
import logging
import signal
import threading
import time

from app import app, process_escalations, ESCALATION_POLL_SECONDS

_STOP = threading.Event()
_MAX_BACKOFF_SECONDS = 60


def _request_shutdown(signum, _frame):
    app.logger.info("RescueIQ worker received shutdown signal %s.", signum)
    _STOP.set()


def main():
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _request_shutdown)
        except (AttributeError, ValueError):
            # Some embedded/test runtimes do not allow signal registration.
            pass

    app.logger.info(
        "RescueIQ escalation worker started (poll=%ss, backend=%s).",
        ESCALATION_POLL_SECONDS,
        "PostgreSQL" if app.config.get("RESCUEIQ_USE_POSTGRES") else "SQLite",
    )
    failure_backoff = max(1, int(ESCALATION_POLL_SECONDS))

    while not _STOP.is_set():
        try:
            process_escalations()
            failure_backoff = max(1, int(ESCALATION_POLL_SECONDS))
            _STOP.wait(failure_backoff)
        except Exception:
            app.logger.exception("RescueIQ escalation worker iteration failed.")
            _STOP.wait(failure_backoff)
            failure_backoff = min(_MAX_BACKOFF_SECONDS, failure_backoff * 2)

    app.logger.info("RescueIQ escalation worker stopped cleanly.")


if __name__ == "__main__":
    main()
