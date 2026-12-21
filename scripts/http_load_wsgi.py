"""CI-only WSGI wrapper for real HTTP load tests.

Gunicorn binds to loopback in the test job. The synthetic client-IP header is
honoured only when the explicit test flag is enabled and the TCP peer is local.
This module is never used by the normal production WSGI entry point.
"""
import ipaddress
import os

from app import app as flask_app


class TestRemoteAddressMiddleware:
    def __init__(self, application):
        self.application = application

    def __call__(self, environ, start_response):
        if os.environ.get("RESCUEIQ_ENABLE_TEST_REMOTE_ADDR") == "1":
            peer = environ.get("REMOTE_ADDR", "")
            if peer in {"127.0.0.1", "::1"}:
                candidate = environ.get("HTTP_X_RESCUEIQ_TEST_REMOTE_ADDR", "")
                try:
                    environ["REMOTE_ADDR"] = str(ipaddress.ip_address(candidate))
                except ValueError:
                    pass
        return self.application(environ, start_response)


app = TestRemoteAddressMiddleware(flask_app)
