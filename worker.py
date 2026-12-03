"""Standalone RescueIQ escalation worker.

Run exactly one worker process for the current SQLite-backed deployment.
The web application must be served separately through a production WSGI server.
"""
import time

from app import app, process_escalations, ESCALATION_POLL_SECONDS


def main():
    app.logger.info("RescueIQ escalation worker started.")
    while True:
        try:
            process_escalations()
        except Exception:
            app.logger.exception("RescueIQ escalation worker failed.")
        time.sleep(ESCALATION_POLL_SECONDS)


if __name__ == "__main__":
    main()
