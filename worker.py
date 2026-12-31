"""Standalone RescueIQ escalation worker.

Run one worker for a SQLite deployment. PostgreSQL deployments may run more
than one worker because due incidents are claimed with row-level locking.
The web application must be served separately through a production WSGI server.
"""
import os
import signal
import threading

# This process owns its own escalation loop; do not also start the WSGI
# module's optional embedded daemon thread during import.
os.environ["RESCUEIQ_DISABLE_EMBEDDED_ESCALATION_WORKER"] = "1"

from app import app, process_escalations, ESCALATION_POLL_SECONDS, USE_POSTGRES, connect, utc_text

_STOP = threading.Event()
_MAX_BACKOFF_SECONDS = 60


def _request_shutdown(signum, _frame):
    app.logger.info("RescueIQ worker received shutdown signal %s.", signum)
    _STOP.set()


def record_worker_heartbeat():
    """Persist a successful escalation-worker check-in for external monitoring."""
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS worker_heartbeat (
                worker_name TEXT PRIMARY KEY,
                last_seen_at TEXT NOT NULL
            )
        """)
        db.execute("""
            INSERT INTO worker_heartbeat(worker_name, last_seen_at)
            VALUES (?, ?)
            ON CONFLICT(worker_name) DO UPDATE SET
                last_seen_at=excluded.last_seen_at
        """, ("escalation", utc_text()))


def run_worker_cycle():
    """Run one escalation pass and heartbeat only after it succeeds."""
    process_escalations()
    record_worker_heartbeat()


def next_failure_backoff(current):
    """Double the retry delay, capped to avoid an unbounded recovery wait."""
    return min(_MAX_BACKOFF_SECONDS, max(1, int(current)) * 2)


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
        "PostgreSQL" if USE_POSTGRES else "SQLite",
    )
    failure_backoff = max(1, int(ESCALATION_POLL_SECONDS))

    while not _STOP.is_set():
        try:
            run_worker_cycle()
            failure_backoff = max(1, int(ESCALATION_POLL_SECONDS))
            _STOP.wait(failure_backoff)
        except Exception:
            app.logger.exception("RescueIQ escalation worker iteration failed.")
            _STOP.wait(failure_backoff)
            failure_backoff = next_failure_backoff(failure_backoff)

    app.logger.info("RescueIQ escalation worker stopped cleanly.")


if __name__ == "__main__":
    main()
