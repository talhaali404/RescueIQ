#!/usr/bin/env python3
"""Preflight external dependencies for the RescueIQ National Emergency Network.

This command is read-only: it checks configuration and service reachability but
never uploads evidence, changes organization data, or sends dispatch requests.
It intentionally never prints credentials or provider URLs containing secrets.
"""
from __future__ import annotations

import os
import sys
from urllib.parse import urlparse

import boto3
import psycopg
import redis
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


def check_evidence_validation() -> tuple[bool, str]:
    """The built-in validator needs no paid scanner or external service."""
    return True, (
        "built-in PDF/JPEG/PNG format, structure and SHA-256 checks are available; "
        "this is not antivirus scanning"
    )

def check_database_security() -> tuple[bool, str]:
    """Require the escalation function to have a pinned PostgreSQL search_path."""
    database_url = os.environ.get("RESCUEIQ_DATABASE_URL", "").strip()
    if not database_url.startswith(("postgresql://", "postgres://")):
        return False, "Supabase PostgreSQL connection is not configured"
    try:
        with psycopg.connect(
            database_url, connect_timeout=5, sslmode="require"
        ) as connection:
            row = connection.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM pg_catalog.pg_proc AS p
                    JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace
                    WHERE n.nspname = 'public'
                      AND p.proname = 'rescueiq_process_escalations'
                      AND p.proconfig @> ARRAY[
                          'search_path=pg_catalog, public'
                      ]::text[]
                )
                """
            ).fetchone()
        if not row or not row[0]:
            return False, "public.rescueiq_process_escalations still has a mutable search_path"
        return True, "escalation function search_path is pinned"
    except Exception:
        return False, "Supabase PostgreSQL security check could not be completed"


def check_storage() -> tuple[bool, str]:
    provider = os.environ.get("RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", "").strip().lower()
    bucket = os.environ.get("RESCUEIQ_EVIDENCE_S3_BUCKET", "").strip()
    endpoint = os.environ.get("RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL", "").strip() or None
    region = os.environ.get("RESCUEIQ_EVIDENCE_S3_REGION", "").strip()
    access = os.environ.get("RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID", "").strip() or None
    secret = os.environ.get("RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY", "") or None

    # A partially specified Supabase endpoint is a configuration error,
    # not a reason to silently fall back to PostgreSQL. This catches missing
    # project-region/endpoint settings while preserving the database fallback
    # when optional S3 credentials are simply not provisioned.
    if provider == "supabase" and bucket and endpoint and not region:
        return False, "Supabase Storage project region is required when an endpoint and bucket are configured"
    if provider == "supabase" and bucket and region and not endpoint:
        return False, "Supabase Storage HTTPS endpoint is required when a bucket and region are configured"

    # The university demo does not require Supabase Storage S3 keys. If the
    # optional provider is not fully configured, verify the existing database
    # fallback column instead of failing the preflight.
    if not (provider == "supabase" and bucket and endpoint and region and access and secret):
        database_url = os.environ.get("RESCUEIQ_DATABASE_URL", "").strip()
        if not database_url.startswith(("postgresql://", "postgres://")):
            return False, "Supabase Storage is optional, but PostgreSQL database fallback is not configured"
        try:
            with psycopg.connect(database_url, connect_timeout=5, sslmode="require") as connection:
                has_fallback = connection.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = 'public'
                          AND table_name = 'organization_evidence'
                          AND column_name = 'content_bytes'
                    )
                    """
                ).fetchone()[0]
            if has_fallback:
                return True, "existing Supabase PostgreSQL database fallback is available; no storage service or paid keys required"
            return False, "apply migration 019_organization_evidence_database_fallback.sql to enable the database evidence fallback"
        except Exception:
            return False, "database evidence fallback could not be verified; check the existing Supabase connection"

    try:
        parsed_endpoint = urlparse(endpoint or "")
        if (
            parsed_endpoint.scheme != "https"
            or not parsed_endpoint.hostname
            or not parsed_endpoint.hostname.endswith(".storage.supabase.co")
            or parsed_endpoint.netloc != parsed_endpoint.hostname
            or parsed_endpoint.path != "/storage/v1/s3"
            or parsed_endpoint.query
            or parsed_endpoint.fragment
            or parsed_endpoint.username
            or parsed_endpoint.password
        ):
            return False, "storage endpoint must be the canonical HTTPS Supabase Storage S3 endpoint"
    except ValueError:
        return False, "Supabase Storage endpoint is invalid"
    if not access or not secret:
        return False, "dedicated server-side Supabase Storage access keys are required"
    try:
        options = {
            "service_name": "s3",
            "region_name": region,
            "config": Config(
                connect_timeout=3,
                read_timeout=8,
                retries={"max_attempts": 1, "mode": "standard"},
                s3={"addressing_style": "path"},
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
    gateway_url = os.environ.get("RESCUEIQ_REALTIME_WS_URL", "").strip()
    if not redis_url and not gateway_url:
        return True, "optional Redis/WebSocket gateway is not configured; REST polling fallback remains active"
    if not redis_url.startswith(("redis://", "rediss://")):
        return False, "RESCUEIQ_REALTIME_REDIS_URL must use redis:// or rediss:// when the optional gateway is enabled"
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


def check_optional_routing() -> tuple[bool, str]:
    """GraphHopper is an optional integration, not a Phase 1 readiness blocker."""
    if not os.environ.get("RESCUEIQ_GRAPHHOPPER_API_KEY", "").strip():
        return True, "optional GraphHopper routing is disabled; road-route requests remain unavailable"
    return True, "GraphHopper API key configured; provider connectivity is not verified"


def main() -> int:
    checks = {
        "Supabase database security": check_database_security(),
        "Evidence storage": check_storage(),
        "Evidence file validation": check_evidence_validation(),
        "Optional road routing": check_optional_routing(),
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
