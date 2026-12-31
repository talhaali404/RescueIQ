#!/usr/bin/env python3
"""Preflight external dependencies for the RescueIQ National Emergency Network.

This command is read-only: it checks configuration and service reachability but
never uploads evidence, changes organization data, or sends dispatch requests.
It intentionally never prints credentials or provider URLs containing secrets.
"""
from __future__ import annotations

import os
import socket
import sys
from datetime import datetime, timezone
from urllib.parse import urlparse

import boto3
import redis
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


def check_clamav() -> tuple[bool, str]:
    host = os.environ.get("RESCUEIQ_CLAMAV_HOST", "").strip()
    if not host:
        return False, "RESCUEIQ_CLAMAV_HOST is missing"
    try:
        port = int(os.environ.get("RESCUEIQ_CLAMAV_PORT", "3310"))
        timeout = float(os.environ.get("RESCUEIQ_CLAMAV_TIMEOUT", "10"))
        max_age = int(os.environ.get("RESCUEIQ_CLAMAV_MAX_SIGNATURE_AGE_SECONDS", "604800"))
        if not 1 <= port <= 65535 or not 1 <= timeout <= 60 or not 3600 <= max_age <= 2592000:
            raise ValueError
        with socket.create_connection((host, port), timeout=timeout) as conn:
            conn.settimeout(timeout)
            conn.sendall(b"zPING\0")
            response = conn.recv(64).split(b"\0", 1)[0]
        if response != b"PONG":
            return False, "ClamAV did not return PONG"
        # Use a separate clamd connection per command; some daemon/proxy
        # configurations close the socket after the first completed command.
        with socket.create_connection((host, port), timeout=timeout) as conn:
            conn.settimeout(timeout)
            conn.sendall(b"zVERSION\0")
            version = bytearray()
            while len(version) < 1024 and b"\0" not in version:
                part = conn.recv(512)
                if not part:
                    break
                version.extend(part)
        parts = bytes(version).split(b"\0", 1)[0].decode("utf-8", "replace").strip().split("/", 2)
        if len(parts) != 3 or not parts[0].startswith("ClamAV ") or not parts[1].isdecimal():
            return False, "ClamAV signature database build date is unavailable"
        built_at = datetime.strptime(parts[2].strip(), "%a %b %d %H:%M:%S %Y").replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - built_at).total_seconds()
        if age < -300 or age > max_age:
            return False, "ClamAV signature database is stale or future-dated"
        return True, f"reachable; PING/PONG passed; signature database age {int(max(0, age))} seconds"
    except (OSError, ValueError, socket.timeout):
        return False, "unreachable or invalid scanner/signature freshness settings"


def check_storage() -> tuple[bool, str]:
    provider = os.environ.get("RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", "").strip().lower()
    bucket = os.environ.get("RESCUEIQ_EVIDENCE_S3_BUCKET", "").strip()
    endpoint = os.environ.get("RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL", "").strip() or None
    region = os.environ.get("RESCUEIQ_EVIDENCE_S3_REGION", "").strip()
    access = os.environ.get("RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID", "").strip() or None
    secret = os.environ.get("RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY", "") or None
    if provider not in {"s3", "r2", "supabase"} or not bucket:
        return False, "S3, R2 or Supabase Storage provider and bucket must be configured"
    if provider in {"r2", "supabase"} and not endpoint:
        return False, "S3-compatible storage endpoint is missing"
    if provider == "supabase" and not region:
        return False, "Supabase Storage project region is missing"
    if endpoint and not endpoint.lower().startswith("https://"):
        return False, "S3-compatible endpoint must use HTTPS"
    if bool(access) != bool(secret):
        return False, "both S3 credentials must be set together"
    try:
        options = {
            "service_name": "s3",
            "region_name": "auto" if provider == "r2" else (region or "us-east-1"),
            "config": Config(
                connect_timeout=3,
                read_timeout=8,
                retries={"max_attempts": 1, "mode": "standard"},
                s3={"addressing_style": "path"} if provider == "supabase" else {},
            ),
        }
        if endpoint:
            options["endpoint_url"] = endpoint
        if access and secret:
            options["aws_access_key_id"] = access
            options["aws_secret_access_key"] = secret
        boto3.client(**options).head_bucket(Bucket=bucket)
        return True, "private bucket reachable; HeadBucket passed"
    except (BotoCoreError, ClientError, ValueError):
        return False, "bucket check failed; verify endpoint, IAM and bucket permissions"


def check_realtime() -> tuple[bool, str]:
    """Validate the server-side WebSocket gateway configuration without exposing secrets."""
    redis_url = os.environ.get("RESCUEIQ_REALTIME_REDIS_URL", "").strip()
    secret = os.environ.get("RESCUEIQ_REALTIME_TICKET_SECRET", "")
    raw_origins = os.environ.get("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", "")
    origins = [item.strip() for item in raw_origins.split(",") if item.strip()]
    if not redis_url.startswith(("redis://", "rediss://")):
        return False, "RESCUEIQ_REALTIME_REDIS_URL must use redis:// or rediss://"
    if len(secret) < 32:
        return False, "RESCUEIQ_REALTIME_TICKET_SECRET must contain at least 32 characters"
    if not 1 <= len(origins) <= 20 or len(set(origins)) != len(origins):
        return False, "Configure 1-20 unique exact HTTPS origins"
    for origin in origins:
        try:
            parsed = urlparse(origin)
            _ = parsed.port
            if (parsed.scheme != "https" or not parsed.hostname or parsed.path
                    or parsed.query or parsed.fragment or parsed.username or parsed.password
                    or f"{parsed.scheme}://{parsed.netloc}" != origin):
                return False, "Allowed origins must be exact HTTPS origins without paths or credentials"
        except ValueError:
            return False, "Allowed origins contain an invalid port or URL"

    gateway_url = os.environ.get("RESCUEIQ_REALTIME_WS_URL", "").strip()
    if gateway_url:
        try:
            parsed_gateway = urlparse(gateway_url)
            _ = parsed_gateway.port
            canonical_gateway_url = f"{parsed_gateway.scheme}://{parsed_gateway.netloc}{parsed_gateway.path}"
            if (parsed_gateway.scheme != "wss" or not parsed_gateway.hostname
                    or parsed_gateway.path != "/ws" or parsed_gateway.query
                    or parsed_gateway.fragment or parsed_gateway.username
                    or parsed_gateway.password or gateway_url != canonical_gateway_url):
                return False, "WebSocket gateway URL must use the canonical wss://host/ws form without credentials, query or fragment"
        except ValueError:
            return False, "WebSocket gateway URL contains an invalid port or URL"

    client = None
    try:
        client = redis.Redis.from_url(
            redis_url, socket_connect_timeout=3, socket_timeout=3
        )
        client.ping()
    except Exception:
        return False, "Configured realtime Redis service is unreachable"
    finally:
        if client is not None:
            client.close()
    return True, "Shared Redis reachable; ticket secret, HTTPS origins and optional WebSocket URL configured"


def main() -> int:
    checks = {
        "Evidence storage": check_storage(),
        "ClamAV malware scanner": check_clamav(),
        "GraphHopper routing": (
            bool(os.environ.get("RESCUEIQ_GRAPHHOPPER_API_KEY", "").strip()),
            "API key configured" if os.environ.get("RESCUEIQ_GRAPHHOPPER_API_KEY", "").strip()
            else "RESCUEIQ_GRAPHHOPPER_API_KEY is missing",
        ),
        "Realtime gateway configuration": check_realtime(),
    }
    failed = False
    print("RescueIQ National Emergency Network dependency preflight")
    for name, (ok, detail) in checks.items():
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
        failed = failed or not ok
    print("Preflight checks configuration and reachability only; it is not an operational acceptance test.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
