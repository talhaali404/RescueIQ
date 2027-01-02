"""Authenticated, fail-closed ClamAV HTTP adapter for managed cloud hosting.

The service keeps uploaded bytes in memory only. ClamAV listens on a private
Unix socket inside the container; no daemon socket is exposed over TCP.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from clamdpy import ClamdUnixSocket

TOKEN = os.environ.get("RESCUEIQ_CLOUD_SCANNER_TOKEN", "")
SOCKET_PATH = os.environ.get("CLAMAV_SOCKET_PATH", "/run/clamav/clamd.ctl")
PORT = int(os.environ.get("PORT", "8080"))
MAX_SCAN_BYTES = int(os.environ.get("RESCUEIQ_CLOUD_SCANNER_MAX_BYTES", str(3 * 1024 * 1024)))
MAX_SIGNATURE_AGE_SECONDS = int(
    os.environ.get("RESCUEIQ_CLOUD_SCANNER_MAX_SIGNATURE_AGE_SECONDS", "604800")
)
MAX_CONCURRENT_SCANS = int(os.environ.get("RESCUEIQ_CLOUD_SCANNER_CONCURRENCY", "4"))
_SCAN_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_SCANS)
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")

if len(TOKEN) < 32:
    raise RuntimeError("RESCUEIQ_CLOUD_SCANNER_TOKEN must contain at least 32 characters.")
if not 1 <= MAX_SCAN_BYTES <= 3 * 1024 * 1024:
    raise RuntimeError("RESCUEIQ_CLOUD_SCANNER_MAX_BYTES must be between 1 byte and 3 MiB.")
if not 3600 <= MAX_SIGNATURE_AGE_SECONDS <= 2_592_000:
    raise RuntimeError("RESCUEIQ_CLOUD_SCANNER_MAX_SIGNATURE_AGE_SECONDS is invalid.")
if not 1 <= MAX_CONCURRENT_SCANS <= 16:
    raise RuntimeError("RESCUEIQ_CLOUD_SCANNER_CONCURRENCY must be between 1 and 16.")


class ScannerUnavailable(RuntimeError):
    """Raised when ClamAV or its signatures cannot provide a trusted result."""


def _clamd() -> ClamdUnixSocket:
    return ClamdUnixSocket(path=SOCKET_PATH)


def _signature_metadata() -> dict[str, Any]:
    try:
        client = _clamd()
        if client.ping() != "PONG":
            raise ScannerUnavailable("ClamAV daemon did not respond.")
        info = client.version()
        signature_date = getattr(info, "signature_date", None)
        engine_version = getattr(info, "version", None)
        signature_number = getattr(info, "signature", None)
        if not isinstance(signature_date, datetime) or not engine_version or signature_number is None:
            raise ScannerUnavailable("ClamAV did not provide complete signature metadata.")
        if signature_date.tzinfo is None:
            signature_date = signature_date.replace(tzinfo=timezone.utc)
        updated_at = signature_date.astimezone(timezone.utc)
        age = (datetime.now(timezone.utc) - updated_at).total_seconds()
        if age < -300 or age > MAX_SIGNATURE_AGE_SECONDS:
            raise ScannerUnavailable("ClamAV signatures are stale or have an invalid timestamp.")
        return {
            "signature_version": f"{engine_version}/{signature_number}",
            "signature_updated_at": updated_at.isoformat(),
        }
    except ScannerUnavailable:
        raise
    except Exception as exc:
        raise ScannerUnavailable("ClamAV is unavailable.") from exc


def _scan_bytes(payload: bytes) -> tuple[str, dict[str, Any]]:
    metadata = _signature_metadata()
    try:
        result = _clamd().instream(io.BytesIO(payload))
        status = getattr(result, "status", None)
        if status == "OK":
            verdict = "CLEAN"
        elif status == "FOUND":
            verdict = "INFECTED"
        else:
            raise ScannerUnavailable("ClamAV returned an indeterminate scan result.")
        return verdict, metadata
    except ScannerUnavailable:
        raise
    except Exception as exc:
        raise ScannerUnavailable("ClamAV scan failed.") from exc


class ScannerHandler(BaseHTTPRequestHandler):
    server_version = "RescueIQCloudScanner"
    sys_version = ""

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(30)

    def log_message(self, fmt: str, *args: Any) -> None:
        # Do not log authorization headers, file names, file contents, or hashes.
        print("scanner_http " + (fmt % args), flush=True)

    def _send_json(self, status: int, body: dict[str, Any]) -> None:
        encoded = json.dumps(body, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(encoded)

    def _authorized(self) -> bool:
        supplied = self.headers.get("X-RescueIQ-Scanner-Token", "")
        if not supplied:
            authorization = self.headers.get("Authorization", "")
            prefix = "Bearer "
            if not authorization.startswith(prefix):
                return False
            supplied = authorization[len(prefix):]
        return hmac.compare_digest(supplied, TOKEN)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/startup":
            try:
                _signature_metadata()
            except ScannerUnavailable:
                self._send_json(503, {"status": "not_ready"})
                return
            self._send_json(200, {"status": "ready"})
            return
        if self.path == "/health":
            if not self._authorized():
                self._send_json(401, {"error": "unauthorized"})
                return
            try:
                metadata = _signature_metadata()
            except ScannerUnavailable:
                self._send_json(503, {"status": "not_ready"})
                return
            self._send_json(200, {"status": "ready", **metadata})
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/v1/scan":
            self._send_json(404, {"error": "not_found"})
            return
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"})
            return
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/octet-stream":
            self._send_json(415, {"error": "unsupported_media_type"})
            return
        raw_length = self.headers.get("Content-Length", "")
        if not raw_length.isascii() or not raw_length.isdecimal():
            self._send_json(411, {"error": "content_length_required"})
            return
        length = int(raw_length)
        if length <= 0 or length > MAX_SCAN_BYTES:
            self._send_json(413, {"error": "scan_size_limit_exceeded"})
            return
        expected_digest = self.headers.get("X-RescueIQ-SHA256", "")
        if not _SHA256_RE.fullmatch(expected_digest):
            self._send_json(400, {"error": "invalid_sha256"})
            return
        if not _SCAN_SLOTS.acquire(blocking=False):
            self._send_json(503, {"error": "scanner_busy"})
            return
        try:
            payload = self.rfile.read(length)
            if len(payload) != length:
                self._send_json(400, {"error": "incomplete_request_body"})
                return
            digest = hashlib.sha256(payload).hexdigest()
            if not hmac.compare_digest(digest.lower(), expected_digest.lower()):
                self._send_json(400, {"error": "sha256_mismatch"})
                return
            try:
                verdict, metadata = _scan_bytes(payload)
            except ScannerUnavailable:
                self._send_json(503, {"error": "scanner_unavailable"})
                return
            self._send_json(200, {
                "verdict": verdict,
                "sha256": digest,
                "scanner": "ClamAV",
                **metadata,
            })
        finally:
            _SCAN_SLOTS.release()


class ScannerHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16
    allow_reuse_address = True


def main() -> None:
    server = ScannerHTTPServer(("0.0.0.0", PORT), ScannerHandler)
    server.serve_forever(poll_interval=0.5)


if __name__ == "__main__":
    main()
