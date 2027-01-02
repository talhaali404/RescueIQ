"""Multi-organization coordination APIs for RescueIQ.

This module extends the existing Flask application without replacing its
authentication, incident model, or database adapter. Organization approval and
dispatch acceptance are human-controlled; an accepted offer is not an
autonomous vehicle dispatch.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import logging
import math
import os
import secrets
import socket
import struct
import time
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache, wraps
from urllib.parse import urlsplit

import boto3
import requests
from rescueiq_cloud_auth import CloudIdentityUnavailable, cloud_scanner_request_headers
from rescueiq_db import set_device_rls_context
from botocore.config import Config
from flask import Blueprint, Response, jsonify, render_template, request, session, stream_with_context
from werkzeug.utils import secure_filename


# Vercel Functions reject request bodies above 4.5 MiB. Keep multipart evidence
# uploads below that platform ceiling; local/self-hosted runtimes retain 10 MiB.
MAX_EVIDENCE_BYTES = (
    3 * 1024 * 1024
    if os.environ.get("VERCEL", "").strip() == "1"
    else 10 * 1024 * 1024
)
MAX_LOCATION_HISTORY_PER_UNIT = 1000
MAX_TELEMETRY_RECEIPTS_PER_DEVICE = 2000
EVIDENCE_CONTENT_TYPES = {
    b"%PDF-": ("application/pdf", "pdf"),
    b"\x89PNG\r\n\x1a\n": ("image/png", "png"),
    b"\xff\xd8\xff": ("image/jpeg", "jpg"),
}



class EvidenceStorageUnavailable(RuntimeError):
    """Raised when private object storage is not configured or reachable."""


class EvidenceMalwareScanUnavailable(RuntimeError):
    """Raised when the configured malware scanner cannot verify an upload."""


class DispatchConfirmationConflict(RuntimeError):
    """Raised to roll back a partial assignment after a concurrent change."""


class InvitationAcceptanceConflict(RuntimeError):
    """Raised to roll back membership changes if an invitation claim is lost."""


def _evidence_environment_namespace():
    """Keep new evidence object keys distinct across Vercel environments."""
    vercel_environment = os.environ.get("VERCEL_ENV", "").strip().lower()
    if vercel_environment in {"production", "preview", "development"}:
        return vercel_environment
    configured_environment = os.environ.get("RESCUEIQ_ENV", "").strip().lower()
    if configured_environment in {"production", "preview", "development"}:
        return configured_environment
    return "development"


def _evidence_storage_config():
    provider = os.environ.get("RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", "").strip().lower()
    bucket = os.environ.get("RESCUEIQ_EVIDENCE_S3_BUCKET", "").strip()
    endpoint = os.environ.get("RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL", "").strip() or None
    region = os.environ.get("RESCUEIQ_EVIDENCE_S3_REGION", "").strip()
    access_key = os.environ.get("RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID", "").strip() or None
    secret_key = os.environ.get("RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY", "") or None
    # Phase 1 production is intentionally restricted to the existing Supabase
    # project. Do not silently accept AWS S3 or Cloudflare R2 credentials: those
    # providers are outside the approved Vercel + Supabase infrastructure scope.
    if provider != "supabase" or not bucket:
        raise EvidenceStorageUnavailable(
            "Evidence storage must use the configured private bucket in the existing Supabase project."
        )
    if not endpoint or not region:
        raise EvidenceStorageUnavailable("The Supabase Storage endpoint and project region are required.")
    try:
        parsed_endpoint = urlsplit(endpoint or "")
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
            raise ValueError("not a canonical Supabase Storage S3 endpoint")
    except ValueError as exc:
        raise EvidenceStorageUnavailable(
            "Evidence storage must use the canonical HTTPS endpoint of the existing Supabase project."
        ) from exc
    if not access_key or not secret_key:
        raise EvidenceStorageUnavailable("Dedicated server-side Supabase Storage access keys are required.")
    return provider, bucket, endpoint, region, access_key, secret_key


@lru_cache(maxsize=4)
def _s3_client(provider, endpoint, region, access_key, secret_key):
    options = {
        "service_name": "s3",
        "region_name": region or "us-east-1",
        "config": Config(
            connect_timeout=3,
            read_timeout=10,
            retries={"max_attempts": 2, "mode": "standard"},
            s3={"addressing_style": "path"} if provider == "supabase" else {},
        ),
    }
    if endpoint:
        options["endpoint_url"] = endpoint
    if access_key and secret_key:
        options["aws_access_key_id"] = access_key
        options["aws_secret_access_key"] = secret_key
    try:
        return boto3.client(**options)
    except Exception as exc:
        raise EvidenceStorageUnavailable("Private evidence storage is unavailable.") from exc


def _evidence_store():
    provider, bucket, endpoint, region, access_key, secret_key = _evidence_storage_config()
    return provider, bucket, _s3_client(provider, endpoint, region, access_key, secret_key)


def cloud_evidence_storage_ready():
    """Verify the configured private cloud bucket is reachable with server credentials."""
    try:
        __provider, bucket, client = _evidence_store()
        client.head_bucket(Bucket=bucket)
    except Exception as exc:
        raise EvidenceStorageUnavailable("Private cloud evidence storage is not ready.") from exc
    return True


def _detected_document(stream):
    stream.seek(0)
    prefix = stream.read(16)
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(0)
    content_type = extension = None
    for signature, detected in EVIDENCE_CONTENT_TYPES.items():
        if prefix.startswith(signature):
            content_type, extension = detected
            break
    if not content_type or size <= 0 or size > MAX_EVIDENCE_BYTES:
        return None
    if not _validate_document_structure(stream, content_type):
        return None
    digest = hashlib.sha256()
    while chunk := stream.read(64 * 1024):
        digest.update(chunk)
    stream.seek(0)
    return content_type, extension, size, digest.hexdigest()


def _validate_document_structure(stream, content_type):
    """Reject malformed/encrypted documents before malware scanning or storage."""
    stream.seek(0)
    try:
        if content_type == "application/pdf":
            from pypdf import PdfReader
            reader = PdfReader(stream, strict=True)
            if reader.is_encrypted:
                return False
            root = reader.trailer.get("/Root")
            if hasattr(root, "get_object"):
                root = root.get_object()
            if root is None or root.get("/OpenAction") is not None or root.get("/AA") is not None:
                return False
            names = root.get("/Names")
            if hasattr(names, "get_object"):
                names = names.get_object()
            if names is not None and (
                    names.get("/JavaScript") is not None
                    or names.get("/EmbeddedFiles") is not None):
                return False
            page_count = len(reader.pages)
            return 1 <= page_count <= 500
        if content_type in {"image/jpeg", "image/png"}:
            from PIL import Image
            with Image.open(stream) as image:
                expected = "JPEG" if content_type == "image/jpeg" else "PNG"
                if image.format != expected:
                    return False
                width, height = image.size
                if width <= 0 or height <= 0 or width * height > 16_000_000:
                    return False
                image.load()
            return True
        return False
    except Exception:
        return False
    finally:
        stream.seek(0)



def _clamav_signature_freshness(host, port, timeout):
    """Fail closed unless clamd reports a parseable, sufficiently fresh database."""
    raw_max_age = os.environ.get("RESCUEIQ_CLAMAV_MAX_SIGNATURE_AGE_SECONDS", "604800").strip()
    if not raw_max_age.isascii() or not raw_max_age.isdecimal():
        raise EvidenceMalwareScanUnavailable("Evidence malware signature freshness setting is invalid.")
    max_age = int(raw_max_age)
    if not 3600 <= max_age <= 2592000:
        raise EvidenceMalwareScanUnavailable("Evidence malware signature freshness setting is invalid.")
    try:
        with socket.create_connection((host, port), timeout=timeout) as connection:
            connection.settimeout(timeout)
            connection.sendall(b"zVERSION\0")
            response = bytearray()
            while len(response) < 1024 and b"\0" not in response:
                part = connection.recv(512)
                if not part:
                    break
                response.extend(part)
    except (OSError, socket.timeout) as exc:
        raise EvidenceMalwareScanUnavailable("Evidence malware scanner is unreachable.") from exc

    version = bytes(response).split(b"\0", 1)[0].decode("utf-8", "replace").strip()
    # clamd VERSION is: ClamAV <engine>/<database-version>/<database-build-date>.
    # A missing or unrecognized build date is not evidence of fresh signatures.
    try:
        parts = version.split("/", 2)
        if len(parts) != 3 or not parts[0].startswith("ClamAV ") or not parts[1].isdecimal():
            raise ValueError("unrecognized ClamAV VERSION response")
        built_at = datetime.strptime(parts[2].strip(), "%a %b %d %H:%M:%S %Y").replace(tzinfo=timezone.utc)
    except (ValueError, TypeError) as exc:
        raise EvidenceMalwareScanUnavailable("Evidence malware signature freshness could not be established.") from exc
    age_seconds = (datetime.now(timezone.utc) - built_at).total_seconds()
    if age_seconds < -300 or age_seconds > max_age:
        raise EvidenceMalwareScanUnavailable("Evidence malware signatures are stale or have an invalid build date.")
    return {
        "database_version": parts[1],
        "signature_age_seconds": int(max(0, age_seconds)),
        "signature_updated_at": built_at.isoformat(),
    }


def _cloud_scanner_config():
    """Return validated credentials and limits for the private cloud scanner API."""
    base_url = os.environ.get("RESCUEIQ_CLOUD_SCANNER_URL", "").strip().rstrip("/")
    token = os.environ.get("RESCUEIQ_CLOUD_SCANNER_TOKEN", "").strip()
    try:
        timeout = float(os.environ.get("RESCUEIQ_CLOUD_SCANNER_TIMEOUT", "20"))
        max_age = int(os.environ.get("RESCUEIQ_CLOUD_SCANNER_MAX_SIGNATURE_AGE_SECONDS", "604800"))
    except (TypeError, ValueError) as exc:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner settings are invalid.") from exc
    parsed = urlsplit(base_url)
    if (
        parsed.scheme != "https" or not parsed.hostname or parsed.username
        or parsed.password or parsed.query or parsed.fragment
        or not token or len(token) < 32
        or not 1 <= timeout <= 60
        or not 3600 <= max_age <= 2592000
    ):
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner settings are invalid.")
    return base_url, token, timeout, max_age


def _cloud_scanner_signature(data, max_age):
    """Validate a cloud scanner signature timestamp and version."""
    if not isinstance(data, dict):
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner returned an invalid response.")
    version = data.get("signature_version")
    raw_updated = data.get("signature_updated_at")
    if not isinstance(version, str) or not version.strip() or len(version) > 128:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner signature version is missing.")
    if not isinstance(raw_updated, str) or len(raw_updated) > 64:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner signature timestamp is missing.")
    try:
        updated_at = datetime.fromisoformat(raw_updated.replace("Z", "+00:00"))
        if updated_at.tzinfo is None:
            raise ValueError("timezone is required")
        age = (datetime.now(timezone.utc) - updated_at.astimezone(timezone.utc)).total_seconds()
    except (TypeError, ValueError) as exc:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner signature timestamp is invalid.") from exc
    if age < -300 or age > max_age:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner signatures are stale or invalid.")
    return version.strip(), updated_at.astimezone(timezone.utc)


def _cloud_scanner_response_json(response):
    """Read a scanner response with a strict memory bound before JSON parsing."""
    body = bytearray()
    try:
        for chunk in response.iter_content(chunk_size=4096):
            if not chunk:
                continue
            body.extend(chunk)
            if len(body) > 16384:
                raise EvidenceMalwareScanUnavailable(
                    "Cloud malware scanner response exceeded the allowed size."
                )
    except EvidenceMalwareScanUnavailable:
        raise
    except requests.RequestException as exc:
        raise EvidenceMalwareScanUnavailable(
            "Cloud malware scanner response could not be read."
        ) from exc
    try:
        return json.loads(bytes(body))
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
        raise EvidenceMalwareScanUnavailable(
            "Cloud malware scanner response is invalid."
        ) from exc


def _cloud_scanner_health():
    """Check authenticated cloud scanner readiness and signature freshness."""
    base_url, token, timeout, max_age = _cloud_scanner_config()
    try:
        headers = cloud_scanner_request_headers(base_url, token, timeout)
        headers["Accept"] = "application/json"
        response = requests.get(
            f"{base_url}/health",
            headers=headers,
            timeout=(3, timeout),
            allow_redirects=False,
            stream=True,
        )
    except CloudIdentityUnavailable as exc:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner identity is unavailable.") from exc
    except requests.RequestException as exc:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner is unreachable.") from exc
    try:
        if response.status_code != 200:
            raise EvidenceMalwareScanUnavailable("Cloud malware scanner is not ready.")
        if not response.headers.get("Content-Type", "").lower().startswith("application/json"):
            raise EvidenceMalwareScanUnavailable("Cloud malware scanner health response type is invalid.")
        data = _cloud_scanner_response_json(response)
    finally:
        response.close()
    if not isinstance(data, dict) or data.get("status") != "ready":
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner is not ready.")
    _cloud_scanner_signature(data, max_age)
    return True


def cloud_scanner_ready():
    """Require a configured, authenticated cloud scanner with fresh signatures."""
    if not os.environ.get("RESCUEIQ_CLOUD_SCANNER_URL", "").strip():
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner is not configured.")
    return _cloud_scanner_health()


def _scan_evidence_cloud(stream, expected_sha256=None):
    """Scan exact evidence bytes through the authenticated cloud scanner contract."""
    base_url, token, timeout, max_age = _cloud_scanner_config()
    stream.seek(0)
    try:
        raw = stream.read(MAX_EVIDENCE_BYTES + 1)
        if not raw or len(raw) > MAX_EVIDENCE_BYTES:
            raise EvidenceMalwareScanUnavailable("Evidence exceeds the cloud scanner size limit.")
        digest = hashlib.sha256(raw).hexdigest()
        if expected_sha256 and not hmac.compare_digest(digest, expected_sha256):
            raise EvidenceMalwareScanUnavailable("Evidence bytes changed before cloud scanning.")
        headers = cloud_scanner_request_headers(base_url, token, timeout)
        headers.update({
            "Content-Type": "application/octet-stream",
            "Accept": "application/json",
            "X-RescueIQ-SHA256": digest,
            "X-RescueIQ-Content-Length": str(len(raw)),
        })
        response = requests.post(
            f"{base_url}/v1/scan",
            data=raw,
            headers=headers,
            timeout=(3, timeout),
            allow_redirects=False,
            stream=True,
        )
    except CloudIdentityUnavailable as exc:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner identity is unavailable.") from exc
    except requests.RequestException as exc:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner is unreachable.") from exc
    finally:
        stream.seek(0)
    try:
        if response.status_code != 200:
            raise EvidenceMalwareScanUnavailable("Cloud malware scanner did not return an accepted verdict.")
        if not response.headers.get("Content-Type", "").lower().startswith("application/json"):
            raise EvidenceMalwareScanUnavailable("Cloud malware scanner response type is invalid.")
        data = _cloud_scanner_response_json(response)
    finally:
        response.close()
    signature_version, signature_updated_at = _cloud_scanner_signature(data, max_age)
    verdict = data.get("verdict") if isinstance(data, dict) else None
    if verdict not in {"CLEAN", "INFECTED"}:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner returned an unknown verdict.")
    if data.get("sha256") != digest:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner verdict does not match the uploaded bytes.")
    scanner = data.get("scanner", "cloud-scanner")
    if not isinstance(scanner, str) or not scanner.strip() or len(scanner) > 128:
        raise EvidenceMalwareScanUnavailable("Cloud malware scanner identity is invalid.")
    return {
        "verdict": verdict,
        "provider": "cloud_http",
        "scanner": scanner.strip(),
        "signature_version": signature_version,
        "signature_updated_at": signature_updated_at.isoformat(),
        "sha256": digest,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    }


def _scan_evidence_basic(stream, expected_sha256=None):
    """Perform bounded format, structure and integrity checks without an external service.

    This is suitable for a university demonstration, not antivirus protection.
    """
    detected = _detected_document(stream)
    if not detected:
        raise EvidenceMalwareScanUnavailable(
            "The document did not pass built-in PDF/JPEG/PNG validation."
        )
    _content_type, _extension, _size, digest = detected
    if expected_sha256 and not hmac.compare_digest(digest, expected_sha256):
        raise EvidenceMalwareScanUnavailable("Evidence bytes changed before validation.")
    return {
        "verdict": "CLEAN",
        "provider": "builtin_validation",
        "scanner": "RescueIQ built-in file validator",
        "sha256": digest,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    }


def _scan_evidence(stream, expected_sha256=None):
    """Prefer optional cloud/ClamAV scanning; otherwise use built-in safe-file checks."""
    if os.environ.get("RESCUEIQ_CLOUD_SCANNER_URL", "").strip():
        return _scan_evidence_cloud(stream, expected_sha256)
    host = os.environ.get("RESCUEIQ_CLAMAV_HOST", "").strip()
    if not host or os.environ.get("VERCEL", "").strip() == "1" or (
        os.environ.get("RESCUEIQ_ENV", "").strip().lower() == "production"
    ):
        return _scan_evidence_basic(stream, expected_sha256)
    try:
        port = int(os.environ.get("RESCUEIQ_CLAMAV_PORT", "3310"))
        timeout = float(os.environ.get("RESCUEIQ_CLAMAV_TIMEOUT", "10"))
    except (TypeError, ValueError) as exc:
        raise EvidenceMalwareScanUnavailable("Evidence malware scanner settings are invalid.") from exc
    if not 1 <= port <= 65535 or not 1 <= timeout <= 60:
        raise EvidenceMalwareScanUnavailable("Evidence malware scanner settings are invalid.")

    # Never accept a clean verdict from a scanner whose signature database
    # cannot be dated or is older than the configured maximum age.
    signature = _clamav_signature_freshness(host, port, timeout)
    stream.seek(0)
    try:
        with socket.create_connection((host, port), timeout=timeout) as connection:
            connection.settimeout(timeout)
            connection.sendall(b"zINSTREAM\0")
            while chunk := stream.read(64 * 1024):
                connection.sendall(struct.pack("!I", len(chunk)))
                connection.sendall(chunk)
            connection.sendall(struct.pack("!I", 0))
            response = bytearray()
            while len(response) < 4096 and b"\0" not in response:
                part = connection.recv(1024)
                if not part:
                    break
                response.extend(part)
    except (OSError, socket.timeout) as exc:
        raise EvidenceMalwareScanUnavailable("Evidence malware scanner is unreachable.") from exc
    finally:
        stream.seek(0)

    result = bytes(response).split(b"\0", 1)[0].decode("utf-8", "replace")
    if result.endswith(": OK"):
        verdict = "CLEAN"
    elif result.endswith(" FOUND"):
        verdict = "INFECTED"
    else:
        raise EvidenceMalwareScanUnavailable("Evidence malware scanner returned an invalid response.")
    return {
        "verdict": verdict,
        "provider": "clamav",
        "scanner": "clamd",
        "signature_version": signature["database_version"],
        "signature_updated_at": signature["signature_updated_at"],
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    }


def _scan_verdict(scan_result):
    """Accept structured scanner results and legacy string test/provider adapters."""
    return scan_result.get("verdict") if isinstance(scan_result, dict) else scan_result


def _scan_metadata(scan_result):
    """Return scanner audit metadata when supplied by the configured adapter."""
    return scan_result if isinstance(scan_result, dict) else {}


def _sse_event_frame(event_name, payload):
    """Serialize one server-sent event with real protocol line delimiters."""
    return (
        f"event: {event_name}\n"
        f"data: {json.dumps(payload, separators=(',', ':'))}\n\n"
    )


def _parse_conversation_notification(raw_event, conversation_id):
    """Return a bounded, conversation-scoped notification or None."""
    if not isinstance(raw_event, str) or len(raw_event.encode("utf-8")) > 4096:
        return None
    try:
        event_data = json.loads(raw_event)
    except (TypeError, json.JSONDecodeError):
        return None
    if (not isinstance(event_data, dict)
            or set(event_data) != {"conversation_id", "message_id"}
            or isinstance(event_data.get("conversation_id"), bool)
            or not isinstance(event_data.get("conversation_id"), int)
            or event_data["conversation_id"] != conversation_id
            or isinstance(event_data.get("message_id"), bool)
            or not isinstance(event_data.get("message_id"), int)
            or not 0 < event_data["message_id"] <= 9223372036854775807):
        return None
    return event_data


def init_organization_schema(connect, use_postgres=False):
    """Create additive, backward-compatible organization/network tables."""
    pk = "BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY" if use_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    fk = "BIGINT" if use_postgres else "INTEGER"
    with connect() as db:
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS organizations (
                id {pk},
                name TEXT NOT NULL,
                organization_type TEXT NOT NULL,
                registration_number TEXT,
                province TEXT NOT NULL,
                district TEXT NOT NULL,
                service_area TEXT,
                contact_email TEXT NOT NULL,
                contact_phone TEXT,
                authorized_representative TEXT NOT NULL DEFAULT '',
                representative_designation TEXT NOT NULL DEFAULT '',
                authorization_basis TEXT NOT NULL DEFAULT '',
                authorization_confirmed INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'PENDING',
                created_by {fk} NOT NULL,
                created_at TEXT NOT NULL,
                reviewed_by {fk},
                reviewed_at TEXT,
                review_note TEXT
            )
        """)
        # Add universal authorization-form fields to existing installations.
        authorization_columns = {
            "authorized_representative": "TEXT NOT NULL DEFAULT ''",
            "representative_designation": "TEXT NOT NULL DEFAULT ''",
            "authorization_basis": "TEXT NOT NULL DEFAULT ''",
            "authorization_confirmed": "INTEGER NOT NULL DEFAULT 0",
        }
        if use_postgres:
            for column, definition in authorization_columns.items():
                db.execute(
                    f"ALTER TABLE organizations ADD COLUMN IF NOT EXISTS {column} {definition}"
                )
        else:
            existing_organization_columns = {
                row["name"] for row in db.execute("PRAGMA table_info(organizations)").fetchall()
            }
            for column, definition in authorization_columns.items():
                if column not in existing_organization_columns:
                    db.execute(f"ALTER TABLE organizations ADD COLUMN {column} {definition}")

        db.execute(f"""
            CREATE TABLE IF NOT EXISTS organization_members (
                id {pk},
                organization_id {fk} NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                user_id {fk} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                member_role TEXT NOT NULL DEFAULT 'OWNER',
                status TEXT NOT NULL DEFAULT 'PENDING',
                created_at TEXT NOT NULL,
                UNIQUE(organization_id, user_id)
            )
        """)
        membership_columns = {
            "organization_suspension_restore": "INTEGER NOT NULL DEFAULT 0",
        }
        if use_postgres:
            for column, definition in membership_columns.items():
                db.execute(
                    f"ALTER TABLE organization_members ADD COLUMN IF NOT EXISTS {column} {definition}"
                )
        else:
            existing_membership_columns = {
                row["name"] for row in db.execute("PRAGMA table_info(organization_members)").fetchall()
            }
            for column, definition in membership_columns.items():
                if column not in existing_membership_columns:
                    db.execute(
                        f"ALTER TABLE organization_members ADD COLUMN {column} {definition}"
                    )

        db.execute(f"""
            CREATE TABLE IF NOT EXISTS organization_invitations (
                id {pk},
                organization_id {fk} NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                invited_email TEXT NOT NULL,
                member_role TEXT NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                invited_by {fk} NOT NULL REFERENCES users(id),
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked_at TEXT,
                accepted_at TEXT,
                accepted_by {fk} REFERENCES users(id)
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_org_invitations_org_expiry ON organization_invitations(organization_id, expires_at, id)")
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS organization_units (
                id {pk},
                organization_id {fk} NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                unit_name TEXT NOT NULL,
                unit_type TEXT NOT NULL,
                registration_code TEXT,
                latitude DOUBLE PRECISION,
                longitude DOUBLE PRECISION,
                availability TEXT NOT NULL DEFAULT 'OFFLINE',
                last_seen_at TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(organization_id, unit_name)
            )
        """)
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS dispatch_requests (
                id {pk},
                incident_id {fk} NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
                organization_id {fk} NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                requested_by {fk} NOT NULL REFERENCES users(id),
                status TEXT NOT NULL DEFAULT 'PENDING',
                message TEXT,
                response_note TEXT,
                created_at TEXT NOT NULL,
                responded_at TEXT,
                unit_id {fk} REFERENCES organization_units(id),
                confirmed_by {fk} REFERENCES users(id),
                confirmed_at TEXT,
                confirmation_note TEXT,
                UNIQUE(incident_id, organization_id)
            )
        """)
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS vehicle_location_history (
                id {pk},
                unit_id {fk} NOT NULL REFERENCES organization_units(id) ON DELETE CASCADE,
                latitude DOUBLE PRECISION NOT NULL,
                longitude DOUBLE PRECISION NOT NULL,
                accuracy DOUBLE PRECISION,
                recorded_at TEXT NOT NULL
            )
        """)
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS organization_unit_devices (
                id {pk},
                unit_id {fk} NOT NULL REFERENCES organization_units(id) ON DELETE CASCADE,
                device_name TEXT NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'ACTIVE',
                created_by {fk} NOT NULL REFERENCES users(id),
                created_at TEXT NOT NULL,
                last_seen_at TEXT,
                last_sequence BIGINT NOT NULL DEFAULT 0,
                revoked_at TEXT
            )
        """)
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS organization_device_telemetry_receipts (
                id {pk},
                device_id {fk} NOT NULL REFERENCES organization_unit_devices(id) ON DELETE CASCADE,
                sequence BIGINT NOT NULL,
                payload_hash TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                updated_current_location INTEGER NOT NULL DEFAULT 0,
                received_at TEXT NOT NULL,
                UNIQUE(device_id, sequence)
            )
        """)
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS network_conversations (
                id {pk},
                incident_id {fk} NOT NULL REFERENCES incidents(id) ON DELETE CASCADE,
                organization_id {fk} NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                created_by {fk} NOT NULL REFERENCES users(id),
                created_at TEXT NOT NULL,
                UNIQUE(incident_id, organization_id)
            )
        """)
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS network_messages (
                id {pk},
                conversation_id {fk} NOT NULL REFERENCES network_conversations(id) ON DELETE CASCADE,
                sender_user_id {fk} NOT NULL REFERENCES users(id),
                message_text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                client_request_id TEXT
            )
        """)
        # Optional client request IDs make message retries idempotent without
        # changing the existing message contract for older clients.
        if use_postgres:
            db.execute(
                "ALTER TABLE network_messages ADD COLUMN IF NOT EXISTS client_request_id TEXT"
            )
        else:
            message_columns = {
                row["name"] for row in db.execute("PRAGMA table_info(network_messages)").fetchall()
            }
            if "client_request_id" not in message_columns:
                db.execute("ALTER TABLE network_messages ADD COLUMN client_request_id TEXT")
        db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_network_message_idempotency
            ON network_messages(conversation_id, sender_user_id, client_request_id)
            WHERE client_request_id IS NOT NULL
        """)
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS organization_conversation_reads (
                id {pk},
                conversation_id {fk} NOT NULL REFERENCES network_conversations(id) ON DELETE CASCADE,
                user_id {fk} NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                last_read_message_id BIGINT NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                UNIQUE(conversation_id, user_id)
            )
        """)
        db.execute(f"""
            CREATE TABLE IF NOT EXISTS organization_evidence (
                id {pk},
                organization_id {fk} NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                uploaded_by {fk} NOT NULL REFERENCES users(id),
                object_key TEXT NOT NULL UNIQUE,
                original_filename TEXT NOT NULL,
                content_type TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                created_at TEXT NOT NULL,
                reviewed_by {fk} REFERENCES users(id),
                reviewed_at TEXT,
                review_note TEXT
            )
        """)
        evidence_columns = {
            "scan_status": "TEXT NOT NULL DEFAULT 'UNKNOWN'",
            "scanned_at": "TEXT",
            "scan_token": "TEXT",
            "scan_claimed_at": "TEXT",
            "scan_provider": "TEXT",
            "scan_signature_version": "TEXT",
            "scan_signature_updated_at": "TEXT",
            # Keep small university-demo evidence files in the existing database
            # when dedicated Supabase Storage S3 credentials are not configured.
            "content_bytes": "BYTEA" if use_postgres else "BLOB",
        }
        if use_postgres:
            for column, definition in evidence_columns.items():
                db.execute(
                    f"ALTER TABLE organization_evidence ADD COLUMN IF NOT EXISTS {column} {definition}"
                )
        else:
            existing_evidence_columns = {
                row["name"] for row in db.execute("PRAGMA table_info(organization_evidence)").fetchall()
            }
            for column, definition in evidence_columns.items():
                if column not in existing_evidence_columns:
                    db.execute(f"ALTER TABLE organization_evidence ADD COLUMN {column} {definition}")
        # A process can die while holding a scan claim. Give pre-migration claims
        # a fresh lease, then let the worker reclaim claims older than 15 minutes.
        claim_now = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")
        db.execute("""
            UPDATE organization_evidence
            SET scan_claimed_at=?
            WHERE scan_token IS NOT NULL AND scan_claimed_at IS NULL
        """, (claim_now,))
        # Legacy evidence predates file-validation metadata. Never treat it as clean.
        # Newly uploaded and successfully scanned evidence always has scanned_at set.
        db.execute("""
            UPDATE organization_evidence
            SET scan_status='UNKNOWN'
            WHERE scanned_at IS NULL
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_org_status_created ON organizations(status, created_at DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_org_members_user ON organization_members(user_id, status)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_org_units_status ON organization_units(organization_id, availability)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_network_units_freshness ON organization_units(last_seen_at DESC, availability)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_vehicle_location_unit_id_desc ON vehicle_location_history(unit_id, id DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_dispatch_org_status ON dispatch_requests(organization_id, status, created_at DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_dispatch_status_id ON dispatch_requests(status, id DESC)")
        # The feature branch may already have initialized the earlier schema.
        # Add assignment fields without dropping or rewriting existing rows.
        dispatch_columns = {
            "unit_id": f"{fk} REFERENCES organization_units(id)",
            "confirmed_by": f"{fk} REFERENCES users(id)",
            "confirmed_at": "TEXT",
            "confirmation_note": "TEXT",
        }
        if use_postgres:
            for column, definition in dispatch_columns.items():
                db.execute(
                    f"ALTER TABLE dispatch_requests ADD COLUMN IF NOT EXISTS {column} {definition}"
                )
        else:
            existing = {
                row["name"] for row in db.execute("PRAGMA table_info(dispatch_requests)").fetchall()
            }
            for column, definition in dispatch_columns.items():
                if column not in existing:
                    db.execute(f"ALTER TABLE dispatch_requests ADD COLUMN {column} {definition}")
        db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_dispatch_confirmed_unit
            ON dispatch_requests(unit_id)
            WHERE unit_id IS NOT NULL AND status='CONFIRMED'
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_network_device_unit_status ON organization_unit_devices(unit_id, status)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_vehicle_location_unit_time ON vehicle_location_history(unit_id, recorded_at DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_network_messages_conversation ON network_messages(conversation_id, id DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_org_evidence_org_status ON organization_evidence(organization_id, status, id DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_org_evidence_scan_claim ON organization_evidence(scan_status, scan_claimed_at, id)")


def install_organization_network(
    app, connect, login_required, admin_required, utc_text,
    record_audit_event=None, limiter=None, rate_limit_key=None, csrf=None,
    verify_password=None, generate_csrf=None, unprotect_totp_secret=None,
    verify_totp=None, consume_recovery_code=None, admin_mfa_required=False,
):
    """Register organization, dispatch, tracking and incident-chat endpoints."""
    bp = Blueprint("network", __name__)

    organization_types = {
        "HOSPITAL", "AMBULANCE_SERVICE", "FIRE_SERVICE", "POLICE",
        "RESCUE_SERVICE", "GOVERNMENT_AGENCY", "NGO", "OTHER"
    }
    unit_types = {
        "AMBULANCE", "FIRE_ENGINE", "POLICE_VEHICLE", "RESCUE_VEHICLE",
        "MEDICAL_UNIT", "BOAT", "OTHER"
    }

    @bp.get("/network")
    @login_required
    def network_portal():
        return render_template(
            "network.html",
            network_is_admin=session.get("role") == "admin",
            network_realtime_ws_url=os.environ.get("RESCUEIQ_REALTIME_WS_URL", "").strip()
        )

    def json_error(message, status=400):
        return jsonify({"error": message}), status

    def payload():
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def device_rate_limit_key():
        authorization = request.headers.get("Authorization", "")
        token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""
        if token:
            digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
            return f"network-device:{digest}"
        return f"network-device-ip:{request.remote_addr or 'unknown'}"

    def network_limit(limit, methods=("POST",), key_func=None):
        if limiter is None:
            return lambda fn: fn
        options = {"methods": list(methods)} if methods else {}
        selected_key_func = key_func or rate_limit_key
        if selected_key_func is not None:
            options["key_func"] = selected_key_func
        return limiter.limit(limit, **options)

    @bp.get("/health/evidence")
    @network_limit("30 per minute", methods=("GET",))
    def evidence_scanner_health():
        """Report the active evidence validation mode without exposing provider details."""
        try:
            if os.environ.get("RESCUEIQ_CLOUD_SCANNER_URL", "").strip():
                _cloud_scanner_health()
                response = jsonify({"status": "ready", "mode": "cloud_antivirus"})
            elif (
                os.environ.get("RESCUEIQ_CLAMAV_HOST", "").strip()
                and os.environ.get("VERCEL", "").strip() != "1"
                and os.environ.get("RESCUEIQ_ENV", "").strip().lower() != "production"
            ):
                host = os.environ.get("RESCUEIQ_CLAMAV_HOST", "").strip()
                port = int(os.environ.get("RESCUEIQ_CLAMAV_PORT", "3310"))
                timeout = float(os.environ.get("RESCUEIQ_CLAMAV_TIMEOUT", "10"))
                if not 1 <= port <= 65535 or not 1 <= timeout <= 60:
                    raise EvidenceMalwareScanUnavailable("scanner configuration is invalid")
                _clamav_signature_freshness(host, port, timeout)
                response = jsonify({"status": "ready", "mode": "clamav"})
            else:
                response = jsonify({
                    "status": "ready",
                    "mode": "basic_validation",
                    "antivirus": False,
                })
        except (EvidenceMalwareScanUnavailable, OSError, ValueError, TypeError):
            response = jsonify({"status": "not_ready"})
            response.status_code = 503
        response.headers["Cache-Control"] = "no-store, max-age=0"
        return response

    def publish_dispatch_events(events):
        """Publish bounded organization-scoped hints through one Redis client."""
        if not events:
            return
        redis_url = (
            os.environ.get("RESCUEIQ_REALTIME_REDIS_URL", "").strip()
            or os.environ.get("RESCUEIQ_RATE_LIMIT_STORAGE_URI", "").strip()
        )
        if not redis_url.startswith(("redis://", "rediss://")):
            return
        publisher = None
        try:
            import redis
            publisher = redis.Redis.from_url(
                redis_url, socket_connect_timeout=2, socket_timeout=2,
                decode_responses=True,
            )
            for organization_id, request_id, status in events:
                publisher.publish(
                    f"rescueiq:network:organization:{organization_id}:dispatch",
                    json.dumps({
                        "event_id": uuid.uuid4().hex,
                        "organization_id": int(organization_id),
                        "organization_id_string": str(organization_id),
                        "dispatch_id": int(request_id),
                        "dispatch_id_string": str(request_id),
                        "status": status,
                        "updated_at": utc_text(),
                    }, separators=(",", ":")),
                )
        except Exception as exc:
            # The database remains authoritative; missed hints are recovered
            # by the client's bounded REST refresh.
            app.logger.warning("Dispatch event publish failed: %s", type(exc).__name__)
        finally:
            if publisher is not None:
                try:
                    publisher.close()
                except Exception:
                    app.logger.warning("Dispatch event publisher cleanup failed")

    def publish_dispatch_event(organization_id, request_id, status):
        publish_dispatch_events([(organization_id, request_id, status)])

    def is_integrity_conflict(exc):
        """Recognize portable SQLite/PostgreSQL constraint failures."""
        sqlstate = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
        return (
            exc.__class__.__name__ == "IntegrityError"
            or (isinstance(sqlstate, str) and sqlstate.startswith("23"))
        )

    def page_window(default_limit=500, maximum_limit=500):
        """Parse a bounded offset page without accepting ambiguous numeric forms."""
        raw_limit = request.args.get("limit")
        raw_offset = request.args.get("offset")
        if raw_limit is None:
            limit = default_limit
        elif (not raw_limit.isascii() or not raw_limit.isdecimal()
              or len(raw_limit) > 3 or str(int(raw_limit)) != raw_limit):
            return None
        else:
            limit = int(raw_limit)
        if raw_offset is None:
            offset = 0
        elif (not raw_offset.isascii() or not raw_offset.isdecimal()
              or len(raw_offset) > 7 or str(int(raw_offset)) != raw_offset):
            return None
        else:
            offset = int(raw_offset)
        if not 1 <= limit <= maximum_limit or offset > 1_000_000:
            return None
        return limit, offset

    def page_response(key, rows, limit, offset, extra=None):
        has_more = len(rows) > limit
        items = []
        for row in rows[:limit]:
            item = dict(row)
            # Keep the legacy numeric fields while exposing exact decimal
            # strings for JavaScript clients and 64-bit database identifiers.
            for field, value in tuple(item.items()):
                if (field == "id" or field.endswith("_id")) and isinstance(value, int) and not isinstance(value, bool):
                    item[f"{field}_string"] = str(value)
            items.append(item)
        result = {key: items,
                  "pagination": {
                      "limit": limit,
                      "offset": offset,
                      "has_more": has_more,
                      "next_offset": offset + limit if has_more else None,
                  }}
        if extra:
            # Pagination metadata belongs under the pagination object so API
            # clients can consume one consistent envelope across all paged
            # network endpoints.
            result["pagination"].update(extra)
        return jsonify(result)

    def begin_network_write(db):
        """Acquire SQLite's write reservation before read/authorize/write workflows."""
        if not app.config.get("RESCUEIQ_USE_POSTGRES"):
            db.execute("BEGIN IMMEDIATE")

    def cancel_organization_dispatches(db, organization_id, reason):
        """Cancel live offers for a suspended organization and quarantine assigned units."""
        dispatch_lock = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
        rows = db.execute(f"""
            SELECT id, status, unit_id FROM dispatch_requests
            WHERE organization_id=? AND status IN ('PENDING', 'ACCEPTED', 'CONFIRMED')
            ORDER BY id{dispatch_lock}
        """, (organization_id,)).fetchall()
        cancelled_count = 0
        for offer in rows:
            updated = db.execute("""
                UPDATE dispatch_requests SET status='CANCELLED', confirmation_note=?
                WHERE id=? AND status IN ('PENDING', 'ACCEPTED', 'CONFIRMED')
            """, (reason[:1000], offer["id"]))
            if updated.rowcount != 1:
                continue
            cancelled_count += 1
            if offer["unit_id"] is not None:
                # A suspended organization cannot keep a unit marked as actively serving.
                # OFFLINE forces an explicit operator review before it becomes available.
                db.execute("""
                    UPDATE organization_units SET availability='OFFLINE'
                    WHERE id=? AND organization_id=? AND availability='BUSY'
                """, (offer["unit_id"], organization_id))
            if record_audit_event:
                record_audit_event(
                    db, "dispatch.offer_cancelled", "dispatch_request", offer["id"],
                    {"organization_id": organization_id, "reason": "organization_suspended",
                     "previous_status": offer["status"]},
                )
        return cancelled_count

    def lock_device_scope(db, device_id, token_hash=None):
        """Lock organization, unit and device in one shared PostgreSQL order.

        Availability and dispatch confirmation both acquire organization before
        unit. Device mutations must follow that same order or a heartbeat can
        hold the unit while waiting for the organization as availability holds
        the organization while waiting for the unit.
        """
        token_clause = " AND d.token_hash=?" if token_hash is not None else ""
        parameters = (device_id, token_hash) if token_hash is not None else (device_id,)
        scope = db.execute(f"""
            SELECT d.unit_id, u.organization_id
            FROM organization_unit_devices d
            JOIN organization_units u ON u.id=d.unit_id
            WHERE d.id=?{token_clause}
        """, parameters).fetchone()
        if not scope:
            return False
        if app.config.get("RESCUEIQ_USE_POSTGRES"):
            db.execute(
                "SELECT id FROM organizations WHERE id=? FOR UPDATE",
                (scope["organization_id"],),
            ).fetchone()
            db.execute(
                "SELECT id FROM organization_units WHERE id=? FOR UPDATE",
                (scope["unit_id"],),
            ).fetchone()
            db.execute(
                "SELECT id FROM organization_unit_devices WHERE id=? FOR UPDATE",
                (device_id,),
            ).fetchone()
        return True

    def lock_organization_unit(db, unit_id):
        """Serialize unit writes after locking its organization first."""
        owner = db.execute(
            "SELECT organization_id FROM organization_units WHERE id=?",
            (unit_id,),
        ).fetchone()
        if not owner:
            return None
        if app.config.get("RESCUEIQ_USE_POSTGRES"):
            db.execute(
                "SELECT id FROM organizations WHERE id=? FOR UPDATE",
                (owner["organization_id"],),
            ).fetchone()
            db.execute(
                "SELECT id FROM organization_units WHERE id=? FOR UPDATE",
                (unit_id,),
            ).fetchone()
        return db.execute("""
            SELECT id, organization_id, availability, latitude, longitude, last_seen_at
            FROM organization_units WHERE id=?
        """, (unit_id,)).fetchone()

    def organization_member(organization_id, allowed_roles=None, db=None, require_active_org=True):
        def lookup(connection):
            return connection.execute("""
                SELECT m.member_role, m.status, o.status AS organization_status
                FROM organization_members m
                JOIN organizations o ON o.id=m.organization_id
                WHERE m.organization_id=? AND m.user_id=?
            """, (organization_id, session.get("user_id"))).fetchone()
        if db is None:
            with connect() as connection:
                row = lookup(connection)
        else:
            row = lookup(db)
        if not row or row["status"] != "ACTIVE":
            return None
        if require_active_org and row["organization_status"] != "ACTIVE":
            return None
        if allowed_roles and row["member_role"] not in allowed_roles:
            return None
        return row

    def lock_organization_member(db, organization_id, allowed_roles=None):
        """Lock the organization before rechecking an actor's membership."""
        if app.config.get("RESCUEIQ_USE_POSTGRES"):
            db.execute(
                "SELECT id FROM organizations WHERE id=? FOR UPDATE",
                (organization_id,),
            ).fetchone()
        return organization_member(organization_id, allowed_roles, db=db)

    def evidence_organization(db, organization_id):
        organization = db.execute("""
            SELECT id, status, created_by FROM organizations WHERE id=?
        """, (organization_id,)).fetchone()
        if not organization:
            return None
        if session.get("role") == "admin":
            return organization
        member = organization_member(organization_id, db=db)
        if member and member["member_role"] in {"OWNER", "ADMIN"}:
            return organization
        # The submitting owner must be able to attach verification documents
        # while the application is pending and the owner membership is pending.
        if (organization["status"] == "PENDING"
                and organization["created_by"] == session.get("user_id")):
            owner = db.execute("""
                SELECT 1 FROM organization_members
                WHERE organization_id=? AND user_id=? AND member_role='OWNER' AND status='PENDING'
            """, (organization_id, session.get("user_id"))).fetchone()
            if owner:
                return organization
        return None

    def member_required(roles=None):
        def decorate(fn):
            @wraps(fn)
            def wrapped(organization_id, *args, **kwargs):
                if not organization_member(organization_id, roles):
                    return json_error("Active organization membership with the required role is required.", 403)
                return fn(organization_id, *args, **kwargs)
            return wrapped
        return decorate

    @bp.post("/api/network/organizations")
    @login_required
    @network_limit("5 per hour")
    def create_organization():
        data = payload()
        text_fields = {
            "name": data.get("name", ""),
            "organization_type": data.get("organization_type", ""),
            "province": data.get("province", ""),
            "district": data.get("district", ""),
            "contact_email": data.get("contact_email", ""),
            "authorized_representative": data.get("authorized_representative", ""),
            "representative_designation": data.get("representative_designation", ""),
            "authorization_basis": data.get("authorization_basis", ""),
            "registration_number": data.get("registration_number", ""),
            "service_area": data.get("service_area", ""),
            "contact_phone": data.get("contact_phone", ""),
        }
        if not all(isinstance(value, str) for value in text_fields.values()):
            return json_error("Organization details must be supplied as text fields.")
        name = text_fields["name"].strip()
        kind = text_fields["organization_type"].strip().upper()
        province = text_fields["province"].strip()
        district = text_fields["district"].strip()
        email = text_fields["contact_email"].strip().lower()
        representative = text_fields["authorized_representative"].strip()
        designation = text_fields["representative_designation"].strip()
        authorization_basis = text_fields["authorization_basis"].strip().upper()
        authorization_confirmed = data.get("authorization_confirmed") is True
        registration = text_fields["registration_number"].strip()
        service_area = text_fields["service_area"].strip()
        phone = text_fields["contact_phone"].strip()
        if len(registration) > 100 or len(service_area) > 500 or len(phone) > 40:
            return json_error("Registration number, service area or contact phone exceeds its allowed length.")
        if not name or len(name) > 160 or kind not in organization_types:
            return json_error("Provide a valid organization name and organization type.")
        if not province or len(province) > 100 or not district or len(district) > 100:
            return json_error("Province and district are required.")
        if not email or len(email) > 254 or "@" not in email:
            return json_error("A valid organization contact email is required.")
        if not representative or len(representative) > 160:
            return json_error("The authorized representative's full name is required.")
        if not designation or len(designation) > 120:
            return json_error("The representative's designation is required.")
        if authorization_basis not in {"OWNER", "BOARD_RESOLUTION", "GOVERNMENT_APPOINTMENT", "POWER_OF_ATTORNEY", "OTHER"}:
            return json_error("Select a valid authorization basis.")
        if not authorization_confirmed:
            return json_error("The authorization declaration must be confirmed before submission.")
        stamp = utc_text()
        try:
            with connect() as db:
                created = db.execute("""
                    INSERT INTO organizations(
                        name, organization_type, registration_number, province,
                        district, service_area, contact_email, contact_phone,
                        authorized_representative, representative_designation,
                        authorization_basis, authorization_confirmed,
                        status, created_by, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'PENDING', ?, ?)
                    RETURNING id
                """, (name, kind, registration or None, province, district,
                      service_area or None, email, phone or None,
                      representative, designation, authorization_basis,
                      session["user_id"], stamp)).fetchone()
                organization_id = created[0]
                db.execute("""
                    INSERT INTO organization_members(
                        organization_id, user_id, member_role, status, created_at
                    ) VALUES (?, ?, 'OWNER', 'PENDING', ?)
                """, (organization_id, session["user_id"], stamp))
                if record_audit_event:
                    record_audit_event(db, "organization.submitted", "organization", organization_id,
                                       {"organization_type": kind, "province": province, "district": district})
        except Exception:
            logging.getLogger("rescueiq.network").exception("Organization registration failed")
            return json_error("Organization registration could not be completed.", 500)
        return jsonify({"organization_id": organization_id, "status": "PENDING",
                        "message": "Organization submitted for administrator verification."}), 201

    @bp.post("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/evidence")
    @login_required
    @network_limit("5 per hour")
    def upload_organization_evidence(organization_id):
        # The base application caps ordinary requests at 1 MiB. This route has
        # its own bounded limit, set before Werkzeug parses multipart content.
        request.max_content_length = MAX_EVIDENCE_BYTES + 1024 * 1024
        with connect() as db:
            if not evidence_organization(db, organization_id):
                return json_error("You cannot upload evidence for this organization.", 403)
        uploaded = request.files.get("document")
        if uploaded is None or not uploaded.filename:
            return json_error("Select a PDF, JPEG or PNG verification document.")
        detected = _detected_document(uploaded.stream)
        if not detected:
            maximum_mib = MAX_EVIDENCE_BYTES // (1024 * 1024)
            return json_error(
                f"Document must be a valid PDF, JPEG or PNG no larger than {maximum_mib} MiB."
            )
        content_type, extension, size, digest = detected
        scan_mode = os.environ.get("RESCUEIQ_EVIDENCE_SCAN_MODE", "inline").strip().lower()
        if scan_mode == "deferred_local" and (
            os.environ.get("VERCEL", "").strip() == "1"
            or os.environ.get("RESCUEIQ_ENV", "").strip().lower() == "production"
        ):
            # Hosted university demos cannot depend on a developer-PC worker.
            # Fall back to the built-in bounded validator instead.
            scan_mode = "inline"
        scan_result = None
        if scan_mode == "inline":
            try:
                scan_result = _scan_evidence(uploaded.stream, expected_sha256=digest)
            except EvidenceMalwareScanUnavailable:
                return json_error("Built-in evidence validation is unavailable; upload was not stored.", 503)
            if _scan_verdict(scan_result) != "CLEAN":
                return json_error("The uploaded document was flagged by file validation and was not stored.", 400)
            initial_scan_status = "CLEAN"
            initial_scanned_at = utc_text()
            object_prefix = "private/organization-evidence"
        elif scan_mode == "deferred_local":
            # Local deferred scanning is a development-only compatibility path.
            # Hosted deployments are converted to inline built-in validation above.
            if (
                os.environ.get("VERCEL", "").strip() == "1"
                or os.environ.get("RESCUEIQ_ENV", "").strip().lower() == "production"
            ):
                return json_error(
                    "Local malware scanning is disabled in cloud production; configure an approved cloud scanner.",
                    503,
                )
            initial_scan_status = "UNKNOWN"
            initial_scanned_at = None
            object_prefix = "private/organization-evidence-pending"
        else:
            return json_error("Evidence scanning mode is invalid; upload was not stored.", 503)
        object_prefix = f"{object_prefix}/{_evidence_environment_namespace()}"
        original = secure_filename(uploaded.filename) or "organization-evidence"
        stem = os.path.splitext(original)[0][:120] or "organization-evidence"
        original = f"{stem}.{extension}"
        evidence_nonce = uuid.uuid4().hex
        storage_client = None
        storage_bucket = None
        content_bytes = None
        try:
            _provider, storage_bucket, storage_client = _evidence_store()
        except EvidenceStorageUnavailable:
            # No extra storage service or S3 access-key setup is needed for a
            # small university demo: keep the bounded evidence bytes in the
            # existing PostgreSQL/SQLite database behind the same auth checks.
            uploaded.stream.seek(0)
            content_bytes = uploaded.stream.read(MAX_EVIDENCE_BYTES + 1)
            uploaded.stream.seek(0)
            if (len(content_bytes) != size or len(content_bytes) > MAX_EVIDENCE_BYTES
                    or hashlib.sha256(content_bytes).hexdigest() != digest):
                return json_error("Evidence integrity check failed before database storage.", 400)
        if storage_client is None:
            object_key = f"database://{_evidence_environment_namespace()}/{organization_id}/{evidence_nonce}.{extension}"
        else:
            object_key = f"{object_prefix}/{organization_id}/{evidence_nonce}.{extension}"
            upload_args = {
                "Bucket": storage_bucket,
                "Key": object_key,
                "Body": uploaded.stream,
                "ContentLength": size,
                "ContentType": content_type,
                "CacheControl": "private, no-store",
                "Metadata": {"sha256": digest},
            }
        # Supabase Storage remains preferred when configured. Otherwise the
        # bounded bytes are stored privately in the existing application DB.
        try:
            if storage_client is not None:
                storage_client.put_object(**upload_args)
            with connect() as db:
                begin_network_write(db)
                # Serialize the final authorization check with organization
                # suspension and membership revocation before committing metadata.
                if app.config.get("RESCUEIQ_USE_POSTGRES"):
                    db.execute(
                        "SELECT id FROM organizations WHERE id=? FOR UPDATE",
                        (organization_id,),
                    ).fetchone()
                if not evidence_organization(db, organization_id):
                    raise PermissionError("Organization access changed during upload.")
                if storage_client is None:
                    row = db.execute("""
                        INSERT INTO organization_evidence(
                            organization_id, uploaded_by, object_key, original_filename,
                            content_type, size_bytes, sha256, status, created_at, scan_status, scanned_at,
                            scan_provider, scan_signature_version, scan_signature_updated_at, content_bytes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, ?, ?, ?, ?) RETURNING id
                    """, (organization_id, session["user_id"], object_key, original,
                          content_type, size, digest, utc_text(),
                          initial_scan_status, initial_scanned_at,
                          _scan_metadata(scan_result).get("provider"),
                          _scan_metadata(scan_result).get("signature_version"),
                          _scan_metadata(scan_result).get("signature_updated_at"),
                          content_bytes)).fetchone()
                else:
                    row = db.execute("""
                        INSERT INTO organization_evidence(
                            organization_id, uploaded_by, object_key, original_filename,
                            content_type, size_bytes, sha256, status, created_at, scan_status, scanned_at,
                            scan_provider, scan_signature_version, scan_signature_updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, ?, ?, ?) RETURNING id
                    """, (organization_id, session["user_id"], object_key, original,
                          content_type, size, digest, utc_text(),
                          initial_scan_status, initial_scanned_at,
                          _scan_metadata(scan_result).get("provider"),
                          _scan_metadata(scan_result).get("signature_version"),
                          _scan_metadata(scan_result).get("signature_updated_at"))).fetchone()
                if record_audit_event:
                    record_audit_event(db, "organization.evidence_uploaded", "organization_evidence", row[0],
                                       {"organization_id": organization_id, "size_bytes": size,
                                        "content_type": content_type, "sha256": digest,
                                        "scan_status": initial_scan_status,
                                        "scan_mode": scan_mode,
                                        "scan_provider": _scan_metadata(scan_result).get("provider"),
                                        "scan_signature_version": _scan_metadata(scan_result).get("signature_version"),
                                        "scan_signature_updated_at": _scan_metadata(scan_result).get("signature_updated_at")})
        except PermissionError:
            if storage_client is not None:
                try:
                    storage_client.delete_object(Bucket=storage_bucket, Key=object_key)
                except Exception:
                    app.logger.exception("Could not remove an uncommitted organization evidence object")
            return json_error("Organization access changed during upload. Retry after refreshing.", 403)
        except Exception:
            if storage_client is not None:
                try:
                    storage_client.delete_object(Bucket=storage_bucket, Key=object_key)
                except Exception:
                    app.logger.exception("Could not remove an uncommitted organization evidence object")
            app.logger.exception("Organization evidence upload failed")
            return json_error("Evidence upload could not be completed.", 503)
        message = (
            "Document is stored privately and awaiting validation."
            if initial_scan_status == "UNKNOWN"
            else (
                "Document passed built-in file and integrity checks (no antivirus scan) and is awaiting administrator review."
                if _scan_metadata(scan_result).get("provider") == "builtin_validation"
                else "Document passed malware scanning and is awaiting administrator review."
            )
        )
        return jsonify({"evidence_id": row[0], "status": "PENDING",
                        "scan_status": initial_scan_status, "message": message}), 201

    @bp.get("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/evidence")
    @login_required
    @network_limit("60 per minute", methods=("GET",))
    def list_organization_evidence(organization_id):
        page = page_window(default_limit=200)
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        with connect() as db:
            if not evidence_organization(db, organization_id):
                return json_error("You cannot view evidence for this organization.", 403)
            rows = db.execute("""
                SELECT id, CAST(id AS TEXT) AS id_string,
                       original_filename, content_type, size_bytes, status,
                       scan_status, scanned_at, created_at, reviewed_at, review_note, scan_provider
                FROM organization_evidence WHERE organization_id=?
                ORDER BY id DESC LIMIT ? OFFSET ?
            """, (organization_id, limit + 1, offset)).fetchall()
        return page_response("evidence", rows, limit, offset)

    @bp.post("/api/network/admin/evidence/<int(min=1,max=9223372036854775807):evidence_id>/review")
    @login_required
    @admin_required
    @network_limit("60 per minute")
    def review_organization_evidence(evidence_id):
        data = payload()
        raw_decision = data.get("decision", "")
        raw_note = data.get("note", "")
        if not isinstance(raw_decision, str) or not isinstance(raw_note, str):
            return json_error("Evidence decision and review note must be text.")
        decision = raw_decision.strip().upper()
        note = raw_note.strip()
        if len(note) > 1000:
            return json_error("Evidence review note must not exceed 1000 characters.")
        if decision not in {"APPROVE", "REJECT"}:
            return json_error("Decision must be APPROVE or REJECT.")
        if decision == "REJECT" and len(note) < 5:
            return json_error("A review note of at least 5 characters is required when rejecting evidence.")
        status = "APPROVED" if decision == "APPROVE" else "REJECTED"
        with connect() as db:
            begin_network_write(db)
            lock_clause = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
            evidence = db.execute(f"""
                SELECT id, organization_id, status, scan_status
                FROM organization_evidence WHERE id=?{lock_clause}
            """, (evidence_id,)).fetchone()
            if not evidence:
                return json_error("Evidence document not found.", 404)
            if evidence["status"] != "PENDING":
                return json_error("Evidence has already been reviewed.", 409)
            if decision == "APPROVE" and evidence["scan_status"] != "CLEAN":
                return json_error("Evidence must pass the configured file-validation checks before it can be approved.", 409)
            updated = db.execute("""
                UPDATE organization_evidence
                SET status=?, reviewed_by=?, reviewed_at=?, review_note=?
                WHERE id=? AND status='PENDING'
            """, (status, session["user_id"], utc_text(), note or None, evidence_id))
            if updated.rowcount != 1:
                return json_error("Evidence status changed during review. Refresh and try again.", 409)
            if record_audit_event:
                record_audit_event(db, "organization.evidence_reviewed", "organization_evidence", evidence_id,
                                   {"organization_id": evidence["organization_id"],
                                    "status": status, "note": note})
        return jsonify({"evidence_id": evidence_id, "status": status})

    @bp.post("/api/network/admin/evidence/<int(min=1,max=9223372036854775807):evidence_id>/rescan")
    @login_required
    @admin_required
    @network_limit("30 per minute")
    def rescan_organization_evidence(evidence_id):
        with connect() as db:
            begin_network_write(db)
            lock_clause = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
            evidence = db.execute(f"""
                SELECT id, organization_id, object_key, size_bytes, sha256, status,
                       scan_token, scan_claimed_at
                FROM organization_evidence WHERE id=?{lock_clause}
            """, (evidence_id,)).fetchone()
            if not evidence:
                return json_error("Evidence document not found.", 404)
            # Do not start a second scan while a worker or another administrator
            # owns a live claim. Stale claims are recoverable after 15 minutes.
            claim_cutoff = utc_text(datetime.now(timezone.utc) - timedelta(minutes=15))
            if (evidence["scan_token"] and evidence["scan_claimed_at"]
                    and evidence["scan_claimed_at"] >= claim_cutoff):
                return json_error("Evidence is already being scanned. Refresh shortly.", 409)
            # Close the approval window before contacting storage or ClamAV.
            # The token fences out any older scan that finishes after this one.
            scan_token = uuid.uuid4().hex
            claimed = db.execute("""
                UPDATE organization_evidence
                SET scan_status='UNKNOWN', scanned_at=NULL, scan_token=?, scan_claimed_at=?
                WHERE id=?
                  AND (scan_token IS NULL OR scan_claimed_at IS NULL OR scan_claimed_at<?)
            """, (scan_token, utc_text(), evidence_id, claim_cutoff))
            if claimed.rowcount != 1:
                return json_error("Evidence is already being scanned. Refresh shortly.", 409)
        def release_scan_claim():
            with connect() as db:
                db.execute("""
                    UPDATE organization_evidence
                    SET scan_status='UNKNOWN', scanned_at=NULL, scan_token=NULL, scan_claimed_at=NULL
                    WHERE id=? AND scan_token=?
                """, (evidence_id, scan_token))

        try:
            if str(evidence["object_key"]).startswith("database://"):
                with connect() as db:
                    content_row = db.execute(
                        "SELECT content_bytes FROM organization_evidence WHERE id=?",
                        (evidence_id,),
                    ).fetchone()
                stored_bytes = content_row["content_bytes"] if content_row else None
                raw = bytes(stored_bytes or b"")
                storage_metadata_mismatch = stored_bytes is None
            else:
                _, bucket, client = _evidence_store()
                response = client.get_object(Bucket=bucket, Key=evidence["object_key"])
                body = response["Body"]
                metadata = response.get("Metadata") or {}
                try:
                    raw = body.read(MAX_EVIDENCE_BYTES + 1)
                finally:
                    body.close()
                storage_metadata_mismatch = (
                    response.get("ContentLength") != evidence["size_bytes"]
                    or metadata.get("sha256") != evidence["sha256"]
                )
                if storage_metadata_mismatch:
                    raw = b""
        except EvidenceStorageUnavailable:
            release_scan_claim()
            return json_error("Private evidence storage is not configured or unavailable.", 503)
        except Exception:
            release_scan_claim()
            app.logger.exception("Organization evidence rescan retrieval failed")
            return json_error("Evidence could not be retrieved for rescanning.", 503)

        digest = hashlib.sha256(raw).hexdigest()
        scan_result = None
        if (storage_metadata_mismatch or len(raw) != evidence["size_bytes"]
                or len(raw) > MAX_EVIDENCE_BYTES or digest != evidence["sha256"]):
            scan_status = "QUARANTINED"
            result = "Stored evidence integrity check failed."
        else:
            try:
                scan_result = _scan_evidence(io.BytesIO(raw), expected_sha256=evidence["sha256"])
                scan_status = "CLEAN" if _scan_verdict(scan_result) == "CLEAN" else "QUARANTINED"
                result = (
                    "Evidence passed built-in file and integrity checks (no antivirus scan)."
                    if scan_status == "CLEAN" and _scan_metadata(scan_result).get("provider") == "builtin_validation"
                    else (
                        "Evidence passed malware and integrity rescan."
                        if scan_status == "CLEAN" else "The configured scanner flagged the document."
                    )
                )
            except EvidenceMalwareScanUnavailable:
                scan_status = "UNKNOWN"
                result = "Evidence validation is unavailable; the document remains blocked."
            except Exception:
                app.logger.exception("Organization evidence malware rescan failed")
                scan_status = "UNKNOWN"
                result = "Evidence validation could not be completed; the document remains blocked."

        with connect() as db:
            updated = db.execute("""
                UPDATE organization_evidence
                SET scan_status=?, scanned_at=?,
                    scan_provider=COALESCE(?, scan_provider),
                    scan_signature_version=COALESCE(?, scan_signature_version),
                    scan_signature_updated_at=COALESCE(?, scan_signature_updated_at),
                    scan_token=NULL, scan_claimed_at=NULL
                WHERE id=? AND scan_token=?
            """, (scan_status, utc_text(),
                  _scan_metadata(scan_result).get("provider"),
                  _scan_metadata(scan_result).get("signature_version"),
                  _scan_metadata(scan_result).get("signature_updated_at"),
                  evidence_id, scan_token))
            if updated.rowcount != 1:
                return json_error("Evidence status changed during rescan. Refresh and retry.", 409)
            if scan_status == "QUARANTINED" and evidence["status"] == "APPROVED":
                # An approved organization's only trust document may have become
                # unsafe or failed integrity verification. Suspend access immediately.
                suspended = db.execute("""
                    UPDATE organizations SET status='SUSPENDED', reviewed_by=?,
                        reviewed_at=?, review_note=?
                    WHERE id=? AND status='ACTIVE'
                """, (session["user_id"], utc_text(),
                      "An approved verification document failed file validation or integrity rescan.",
                      evidence["organization_id"]))
                if suspended.rowcount == 1:
                    db.execute("""
                        UPDATE organization_members SET status='SUSPENDED', organization_suspension_restore=1
                        WHERE organization_id=? AND status='ACTIVE'
                    """, (evidence["organization_id"],))
                    db.execute("""
                        UPDATE organization_invitations SET revoked_at=?
                        WHERE organization_id=? AND accepted_at IS NULL AND revoked_at IS NULL
                    """, (utc_text(), evidence["organization_id"]))
                    cancel_organization_dispatches(
                        db, evidence["organization_id"],
                        "Organization suspended after an approved verification document failed file validation or integrity rescan.",
                    )
                    if record_audit_event:
                        record_audit_event(
                            db, "organization.suspended_evidence_quarantine",
                            "organization", evidence["organization_id"],
                            {"evidence_id": evidence_id, "scan_status": scan_status}
                        )
            if record_audit_event:
                record_audit_event(db, "organization.evidence_rescanned", "organization_evidence", evidence_id,
                                   {"organization_id": evidence["organization_id"],
                                    "scan_status": scan_status})
        return jsonify({"evidence_id": evidence_id, "scan_status": scan_status,
                        "message": result})

    @bp.get("/api/network/evidence/<int(min=1,max=9223372036854775807):evidence_id>/download")
    @login_required
    @network_limit("30 per minute", methods=("GET",))
    def download_organization_evidence(evidence_id):
        with connect() as db:
            evidence = db.execute("""
                SELECT id, organization_id, object_key, original_filename, content_type,
                       size_bytes, sha256, scan_status, status
                FROM organization_evidence WHERE id=?
            """, (evidence_id,)).fetchone()
            if not evidence or not evidence_organization(db, evidence["organization_id"]):
                return json_error("Evidence document not found.", 404)
            if evidence["scan_status"] != "CLEAN":
                return json_error("Evidence is quarantined pending successful file and integrity validation.", 423)
        try:
            if str(evidence["object_key"]).startswith("database://"):
                with connect() as db:
                    content_row = db.execute(
                        "SELECT content_bytes FROM organization_evidence WHERE id=?",
                        (evidence_id,),
                    ).fetchone()
                stored_bytes = content_row["content_bytes"] if content_row else None
                raw = bytes(stored_bytes or b"")
                storage_metadata_mismatch = stored_bytes is None
            else:
                _, bucket, client = _evidence_store()
                stored = client.get_object(Bucket=bucket, Key=evidence["object_key"])
                body = stored["Body"]
                metadata = stored.get("Metadata") or {}
                try:
                    raw = body.read(MAX_EVIDENCE_BYTES + 1)
                finally:
                    body.close()
                storage_metadata_mismatch = (
                    stored.get("ContentLength") != evidence["size_bytes"]
                    or metadata.get("sha256") != evidence["sha256"]
                )
            if (storage_metadata_mismatch
                    or len(raw) != evidence["size_bytes"]
                    or len(raw) > MAX_EVIDENCE_BYTES
                    or hashlib.sha256(raw).hexdigest() != evidence["sha256"]):
                app.logger.error("Organization evidence content integrity check failed for evidence %s", evidence_id)
                # Persist the integrity failure as quarantine. Returning 423
                # without changing scan_status would leave a corrupted object
                # marked CLEAN and eligible for later download attempts.
                with connect() as db:
                    begin_network_write(db)
                    quarantined = db.execute("""
                        UPDATE organization_evidence
                        SET scan_status='QUARANTINED', scanned_at=NULL,
                            scan_token=NULL, scan_claimed_at=NULL
                        WHERE id=? AND scan_status='CLEAN'
                    """, (evidence_id,))
                    if quarantined.rowcount == 1:
                        if evidence["status"] == "APPROVED":
                            suspended = db.execute("""
                                UPDATE organizations
                                SET status='SUSPENDED', reviewed_by=NULL,
                                    reviewed_at=?, review_note=?
                                WHERE id=? AND status='ACTIVE'
                            """, (utc_text(),
                                  "An approved verification document failed download integrity verification.",
                                  evidence["organization_id"]))
                            if suspended.rowcount == 1:
                                db.execute("""
                                    UPDATE organization_members
                                    SET status='SUSPENDED', organization_suspension_restore=1
                                    WHERE organization_id=? AND status='ACTIVE'
                                """, (evidence["organization_id"],))
                                db.execute("""
                                    UPDATE organization_invitations SET revoked_at=?
                                    WHERE organization_id=? AND accepted_at IS NULL AND revoked_at IS NULL
                                """, (utc_text(), evidence["organization_id"]))
                                cancel_organization_dispatches(
                                    db, evidence["organization_id"],
                                    "Organization suspended after an approved verification document failed integrity verification.",
                                )
                                if record_audit_event:
                                    record_audit_event(
                                        db, "organization.suspended_evidence_quarantine",
                                        "organization", evidence["organization_id"],
                                        {"evidence_id": evidence_id,
                                         "scan_status": "QUARANTINED",
                                         "source": "download_integrity_check"},
                                    )
                        if record_audit_event:
                            record_audit_event(
                                db, "organization.evidence_quarantined",
                                "organization_evidence", evidence_id,
                                {"organization_id": evidence["organization_id"],
                                 "reason": "stored_object_integrity_mismatch",
                                 "source": "download_integrity_check"},
                            )
                return json_error("Evidence integrity verification failed; download is blocked pending administrator review.", 423)
        except EvidenceStorageUnavailable:
            return json_error("Private evidence storage is not configured or unavailable.", 503)
        except Exception:
            app.logger.exception("Organization evidence download failed")
            return json_error("Evidence document could not be retrieved.", 503)

        # Recheck authorization and scan state after the bounded object read.
        # A concurrent rescan/revocation that began during storage I/O must
        # prevent this response from releasing the bytes.
        with connect() as db:
            current = db.execute("""
                SELECT scan_status FROM organization_evidence WHERE id=?
            """, (evidence_id,)).fetchone()
            if (not current or current["scan_status"] != "CLEAN"
                    or not evidence_organization(db, evidence["organization_id"])):
                return json_error("Evidence authorization or scan status changed; download is blocked.", 423)

        filename = secure_filename(evidence["original_filename"]) or "organization-evidence"
        response = Response(raw, content_type=evidence["content_type"])
        response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        response.headers["Content-Length"] = str(evidence["size_bytes"])
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @bp.get("/api/network/organizations")
    @login_required
    @network_limit("60 per minute", methods=("GET",))
    def my_organizations():
        page = page_window()
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        with connect() as db:
            rows = db.execute("""
                SELECT o.id, CAST(o.id AS TEXT) AS id_string,
                       o.name, o.organization_type, o.province, o.district,
                       o.status, m.member_role, m.status AS membership_status
                FROM organizations o
                JOIN organization_members m ON m.organization_id=o.id
                WHERE m.user_id=? AND m.status<>'REVOKED'
                ORDER BY o.id DESC LIMIT ? OFFSET ?
            """, (session["user_id"], limit + 1, offset)).fetchall()
        return page_response("organizations", rows, limit, offset)

    @bp.get("/api/network/admin/organizations")
    @login_required
    @admin_required
    @network_limit("60 per minute", methods=("GET",))
    def pending_organizations():
        status = str(request.args.get("status", "PENDING")).upper()
        if status not in {"PENDING", "ACTIVE", "REJECTED", "SUSPENDED", "ALL"}:
            return json_error("Invalid organization status.")
        page = page_window(default_limit=200)
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        with connect() as db:
            rows = db.execute("""
                SELECT id, CAST(id AS TEXT) AS id_string,
                       name, organization_type, registration_number, province,
                       district, service_area, contact_email, contact_phone,
                       authorized_representative, representative_designation,
                       authorization_basis, authorization_confirmed,
                       status, created_by, created_at, review_note,
                       (SELECT COUNT(*) FROM organization_evidence e
                        WHERE e.organization_id=organizations.id) AS evidence_count,
                       (SELECT COUNT(*) FROM organization_evidence e
                        WHERE e.organization_id=organizations.id
                          AND e.status='APPROVED' AND e.scan_status='CLEAN') AS verified_evidence_count,
                       (SELECT COUNT(*) FROM organization_evidence e
                        WHERE e.organization_id=organizations.id
                          AND (e.scan_status<>'CLEAN' OR e.status<>'APPROVED')) AS outstanding_evidence_count
                FROM organizations
                WHERE (?='ALL' OR status=?)
                ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?
            """, (status, status, limit + 1, offset)).fetchall()
        return page_response("organizations", rows, limit, offset)

    @bp.post("/api/network/admin/organizations/<int(min=1,max=9223372036854775807):organization_id>/review")
    @login_required
    @admin_required
    @network_limit("30 per minute")
    def review_organization(organization_id):
        data = payload()
        raw_decision = data.get("decision", "")
        raw_note = data.get("note", "")
        if not isinstance(raw_decision, str) or not isinstance(raw_note, str):
            return json_error("Decision and review note must be text.")
        decision = raw_decision.strip().upper()
        note = raw_note.strip()
        if len(note) > 1000:
            return json_error("Review note must not exceed 1000 characters.")
        if decision not in {"APPROVE", "REJECT", "SUSPEND", "REACTIVATE"}:
            return json_error("Decision must be APPROVE, REJECT, SUSPEND or REACTIVATE.")
        if decision in {"REJECT", "SUSPEND"} and len(note) < 5:
            return json_error("A review note of at least 5 characters is required when rejecting or suspending an organization.")
        stamp = utc_text()
        with connect() as db:
            begin_network_write(db)
            current = db.execute("SELECT id, status FROM organizations WHERE id=?",
                                 (organization_id,)).fetchone()
            if not current:
                return json_error("Organization not found.", 404)
            transitions = {
                "PENDING": {"APPROVE": "ACTIVE", "REJECT": "REJECTED"},
                "ACTIVE": {"SUSPEND": "SUSPENDED"},
                "SUSPENDED": {"REACTIVATE": "ACTIVE"},
                "REJECTED": {},
            }
            status = transitions.get(current["status"], {}).get(decision)
            if status is None:
                return json_error("That review decision is not allowed from the current organization status.", 409)
            if status == "ACTIVE":
                # Serialize activation with concurrent evidence rescans/reviews.
                # A rescan claim changes scan_status to UNKNOWN in its own
                # transaction; lock approved evidence rows before evaluating
                # their current scan state.
                lock_clause = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
                db.execute(f"""
                    SELECT id FROM organization_evidence
                    WHERE organization_id=? AND status='APPROVED'{lock_clause}
                """, (organization_id,)).fetchall()
                evidence_state = db.execute("""
                    SELECT COUNT(*) AS approved_count,
                           SUM(CASE WHEN scan_status='CLEAN' THEN 1 ELSE 0 END) AS clean_count
                    FROM organization_evidence
                    WHERE organization_id=? AND status='APPROVED'
                """, (organization_id,)).fetchone()
                approved_count = int(evidence_state["approved_count"] or 0)
                clean_count = int(evidence_state["clean_count"] or 0)
                if approved_count < 1 or clean_count != approved_count:
                    return json_error(
                        "Every approved verification document must pass file validation before activating this organization. Resolve any pending or quarantined document first.",
                        409,
                    )
            updated = db.execute("""
                UPDATE organizations SET status=?, reviewed_by=?, reviewed_at=?, review_note=?
                WHERE id=? AND status=?
            """, (status, session["user_id"], stamp, note or None,
                  organization_id, current["status"]))
            if updated.rowcount != 1:
                return json_error("Organization status changed during review. Refresh and try again.", 409)
            if status == "SUSPENDED":
                db.execute("""
                    UPDATE organization_members
                    SET status='SUSPENDED', organization_suspension_restore=1
                    WHERE organization_id=? AND status='ACTIVE'
                """, (organization_id,))
                revoked_invitations = db.execute("""
                    UPDATE organization_invitations SET revoked_at=?
                    WHERE organization_id=? AND accepted_at IS NULL AND revoked_at IS NULL
                """, (stamp, organization_id))
                if revoked_invitations.rowcount and record_audit_event:
                    record_audit_event(
                        db, "organization.invitations_revoked_on_suspension",
                        "organization", organization_id,
                        {"count": revoked_invitations.rowcount},
                    )
                cancel_organization_dispatches(
                    db, organization_id, note or "Organization suspended by administrator."
                )
            elif status == "ACTIVE":
                if current["status"] == "PENDING":
                    # Initial approval activates only the pending owner.
                    db.execute("""
                        UPDATE organization_members
                        SET status='ACTIVE', organization_suspension_restore=0
                        WHERE organization_id=? AND status='PENDING'
                    """, (organization_id,))
                else:
                    # Restore only members who were active immediately before
                    # organization suspension. Independently suspended members
                    # retain their suspension after the organization reactivates.
                    db.execute("""
                        UPDATE organization_members
                        SET status='ACTIVE', organization_suspension_restore=0
                        WHERE organization_id=? AND status='SUSPENDED'
                          AND organization_suspension_restore=1
                    """, (organization_id,))
            if record_audit_event:
                record_audit_event(db, "organization.reviewed", "organization", organization_id,
                                   {"before": current["status"], "after": status, "note": note})
        return jsonify({"organization_id": organization_id, "status": status})

    @bp.get("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/members")
    @login_required
    @member_required({"OWNER", "ADMIN"})
    @network_limit("60 per minute", methods=("GET",))
    def list_organization_members(organization_id):
        page = page_window()
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        raw_search = request.args.get("q", "")
        if not isinstance(raw_search, str) or len(raw_search) > 200:
            return json_error("Member search must be 200 characters or fewer.")
        search = raw_search.strip().lower()
        status_filter = request.args.get("status", "ALL").strip().upper()
        if status_filter not in {"ALL", "ACTIVE", "PENDING", "SUSPENDED", "REVOKED"}:
            return json_error("Select a valid membership status filter.")
        where = ["m.organization_id=?"]
        params = [organization_id]
        if search:
            pattern = f"%{search}%"
            where.append("(LOWER(COALESCE(u.name, '')) LIKE ? OR LOWER(COALESCE(u.email, '')) LIKE ? OR LOWER(m.member_role) LIKE ? OR LOWER(m.status) LIKE ?)")
            params.extend((pattern, pattern, pattern, pattern))
        if status_filter != "ALL":
            where.append("m.status=?")
            params.append(status_filter)
        where_sql = " AND ".join(where)
        with connect() as db:
            rows = db.execute(f"""
                SELECT m.user_id, CAST(m.user_id AS TEXT) AS user_id_string,
                       u.name, u.email, m.member_role, m.status, m.created_at
                FROM organization_members m JOIN users u ON u.id=m.user_id
                WHERE {where_sql}
                ORDER BY m.member_role, u.name, m.user_id LIMIT ? OFFSET ?
            """, (*params, limit + 1, offset)).fetchall()
            total_count = db.execute(
                f"SELECT COUNT(*) AS total_count FROM organization_members m JOIN users u ON u.id=m.user_id WHERE {where_sql}",
                tuple(params),
            ).fetchone()["total_count"]
        return page_response("members", rows, limit, offset, {"total_count": int(total_count)})

    @bp.post("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/members")
    @login_required
    @member_required({"OWNER", "ADMIN"})
    @network_limit("30 per hour")
    def add_organization_member(organization_id):
        data = payload()
        raw_email = data.get("email", "")
        raw_role = data.get("member_role", "VIEWER")
        if not isinstance(raw_email, str) or not isinstance(raw_role, str):
            return json_error("Email and member role must be text.")
        email = raw_email.strip().lower()
        role = raw_role.strip().upper()
        if not email or len(email) > 254 or "@" not in email:
            return json_error("A valid existing RescueIQ account email is required.")
        if role not in {"ADMIN", "DISPATCHER", "DRIVER", "VIEWER"}:
            return json_error("Select a valid organization member role.")
        try:
            with connect() as db:
                begin_network_write(db)
                actor = lock_organization_member(db, organization_id, {"OWNER", "ADMIN"})
                if not actor:
                    return json_error("Active organization membership is required.", 403)
                organization = db.execute(
                    "SELECT status FROM organizations WHERE id=?", (organization_id,)
                ).fetchone()
                if not organization or organization["status"] != "ACTIVE":
                    return json_error("Only verified organizations can add members.", 403)
                # The UI hides administrator assignment from ADMIN members,
                # but enforce that privilege boundary on the API as well.
                if actor["member_role"] == "ADMIN" and role == "ADMIN":
                    return json_error("Only the organization owner can add administrators.", 403)
                user = db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
                if not user:
                    return json_error("No RescueIQ account exists for that email. The person must register first.", 404)
                target_lock = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
                existing = db.execute(f"""
                    SELECT member_role, status FROM organization_members
                    WHERE organization_id=? AND user_id=?{target_lock}
                """, (organization_id, user["id"])).fetchone()
                previous_role = None
                if existing:
                    if existing["status"] == "ACTIVE" and existing["member_role"] == role:
                        return jsonify({"organization_id": organization_id, "user_id": user["id"],
                                        "member_role": role, "status": "ACTIVE"}), 200
                    if existing["status"] != "REVOKED":
                        return json_error("This account already has an active or suspended membership.", 409)
                    if actor["member_role"] == "ADMIN" and existing["member_role"] == "ADMIN":
                        return json_error("Only the organization owner can reinstate an administrator.", 403)
                    previous_role = existing["member_role"]
                    restored = db.execute("""
                        UPDATE organization_members
                        SET member_role=?, status='ACTIVE', organization_suspension_restore=0
                        WHERE organization_id=? AND user_id=? AND status='REVOKED'
                    """, (role, organization_id, user["id"]))
                    if restored.rowcount != 1:
                        return json_error("Membership changed concurrently. Refresh and try again.", 409)
                    event_name = "organization.member_reinstated"
                else:
                    db.execute("""
                        INSERT INTO organization_members(
                            organization_id, user_id, member_role, status, created_at
                        ) VALUES (?, ?, ?, 'ACTIVE', ?)
                    """, (organization_id, user["id"], role, utc_text()))
                    event_name = "organization.member_added"
                if record_audit_event:
                    details = {"user_id": user["id"], "member_role": role}
                    if previous_role is not None:
                        details["previous_role"] = previous_role
                    record_audit_event(db, event_name, "organization", organization_id, details)
        except Exception as exc:
            if is_integrity_conflict(exc):
                return json_error("This account is already a member of the organization.", 409)
            app.logger.exception("Organization member invitation failed")
            return json_error("Organization membership could not be saved.", 500)
        return jsonify({"organization_id": organization_id, "user_id": user["id"],
                        "member_role": role, "status": "ACTIVE"}), 201

    @bp.patch("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/members/<int(min=1,max=9223372036854775807):user_id>")
    @login_required
    @member_required({"OWNER", "ADMIN"})
    @network_limit("60 per hour")
    def update_organization_member(organization_id, user_id):
        data = payload()
        raw_role = data.get("member_role", "")
        if not isinstance(raw_role, str):
            return json_error("Member role must be text.")
        role = raw_role.strip().upper()
        if role not in {"ADMIN", "DISPATCHER", "DRIVER", "VIEWER"}:
            return json_error("Select a valid organization member role.")
        with connect() as db:
            begin_network_write(db)
            actor = lock_organization_member(db, organization_id, {"OWNER", "ADMIN"})
            if not actor:
                return json_error("Active organization membership is required.", 403)
            target_lock = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
            target = db.execute(f"""
                SELECT member_role, status FROM organization_members
                WHERE organization_id=? AND user_id=?{target_lock}
            """, (organization_id, user_id)).fetchone()
            if not target or target["status"] != "ACTIVE":
                return json_error("Active organization member not found.", 404)
            if target["member_role"] == "OWNER":
                return json_error("The organization owner role cannot be changed here.", 409)
            if actor["member_role"] == "ADMIN" and (
                role == "ADMIN" or target["member_role"] == "ADMIN"
            ):
                return json_error("Only the organization owner can manage administrator roles.", 403)
            if target["member_role"] == role:
                return jsonify({"organization_id": organization_id, "user_id": user_id,
                                "member_role": role, "status": "ACTIVE"}), 200
            updated = db.execute("""
                UPDATE organization_members SET member_role=?
                WHERE organization_id=? AND user_id=? AND status='ACTIVE' AND member_role=?
            """, (role, organization_id, user_id, target["member_role"]))
            if updated.rowcount != 1:
                return json_error("Member role changed concurrently. Refresh and try again.", 409)
            if record_audit_event:
                record_audit_event(db, "organization.member_role_changed", "organization", organization_id,
                                   {"user_id": user_id, "before": target["member_role"], "after": role})
        return jsonify({"organization_id": organization_id, "user_id": user_id,
                        "member_role": role, "status": "ACTIVE"})

    @bp.delete("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/members/<int(min=1,max=9223372036854775807):user_id>")
    @login_required
    @member_required({"OWNER", "ADMIN"})
    @network_limit("60 per hour")
    def revoke_organization_member(organization_id, user_id):
        with connect() as db:
            begin_network_write(db)
            actor = lock_organization_member(db, organization_id, {"OWNER", "ADMIN"})
            if not actor:
                return json_error("Active organization membership is required.", 403)
            target_lock = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
            target = db.execute(f"""
                SELECT m.member_role, m.status, u.email
                FROM organization_members m JOIN users u ON u.id=m.user_id
                WHERE m.organization_id=? AND m.user_id=?{target_lock}
            """, (organization_id, user_id)).fetchone()
            if not target:
                return json_error("Organization member not found.", 404)
            if target["status"] == "REVOKED":
                return jsonify({"organization_id": organization_id, "user_id": user_id,
                                "status": "REVOKED"}), 200
            if target["status"] != "ACTIVE":
                return json_error("Only an active organization member can be revoked.", 409)
            if target["member_role"] == "OWNER":
                return json_error("The organization owner cannot be removed here.", 409)
            if actor["member_role"] == "ADMIN" and target["member_role"] == "ADMIN":
                return json_error("Only the organization owner can revoke an administrator.", 403)
            revoked = db.execute("""
                UPDATE organization_members SET status='REVOKED'
                WHERE organization_id=? AND user_id=? AND status='ACTIVE' AND member_role=?
            """, (organization_id, user_id, target["member_role"]))
            if revoked.rowcount != 1:
                return json_error("Membership changed concurrently. Refresh and try again.", 409)
            # A revoked member must not retain a still-live invitation that
            # could silently reactivate the same account later.
            invalidated = db.execute("""
                UPDATE organization_invitations SET revoked_at=?
                WHERE organization_id=? AND lower(invited_email)=lower(?)
                  AND accepted_at IS NULL AND revoked_at IS NULL
            """, (utc_text(), organization_id, target["email"]))
            if record_audit_event:
                record_audit_event(db, "organization.member_revoked", "organization", organization_id,
                                   {"user_id": user_id, "member_role": target["member_role"],
                                    "pending_invitations_revoked": invalidated.rowcount})
                if invalidated.rowcount:
                    record_audit_event(
                        db, "organization.invitations_revoked_on_member_removal",
                        "organization", organization_id,
                        {"user_id": user_id, "count": invalidated.rowcount},
                    )
        return jsonify({"organization_id": organization_id, "user_id": user_id, "status": "REVOKED"})

    @bp.get("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/invitations")
    @login_required
    @member_required({"OWNER", "ADMIN"})
    @network_limit("60 per minute", methods=("GET",))
    def list_organization_invitations(organization_id):
        page = page_window()
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        raw_search = request.args.get("q", "")
        if not isinstance(raw_search, str) or len(raw_search) > 200:
            return json_error("Invitation search must be 200 characters or fewer.")
        search = raw_search.strip().lower()
        status_filter = request.args.get("status", "ALL").strip().upper()
        if status_filter not in {"ALL", "PENDING", "ACCEPTED", "EXPIRED", "REVOKED"}:
            return json_error("Select a valid invitation status filter.")
        where = ["organization_id=?"]
        params = [organization_id]
        if search:
            pattern = f"%{search}%"
            where.append("(LOWER(invited_email) LIKE ? OR LOWER(member_role) LIKE ?)")
            params.extend((pattern, pattern))
        now = utc_text()
        status_conditions = {
            "PENDING": "accepted_at IS NULL AND revoked_at IS NULL AND expires_at>?",
            "ACCEPTED": "accepted_at IS NOT NULL",
            "EXPIRED": "accepted_at IS NULL AND revoked_at IS NULL AND expires_at<=?",
            "REVOKED": "revoked_at IS NOT NULL",
        }
        if status_filter != "ALL":
            where.append(status_conditions[status_filter])
            if status_filter in {"PENDING", "EXPIRED"}:
                params.append(now)
        where_sql = " AND ".join(where)
        with connect() as db:
            rows = db.execute(f"""
                SELECT id, CAST(id AS TEXT) AS id_string,
                       invited_email, member_role, invited_by, created_at,
                       expires_at, revoked_at, accepted_at, accepted_by
                FROM organization_invitations
                WHERE {where_sql}
                ORDER BY id DESC LIMIT ? OFFSET ?
            """, (*params, limit + 1, offset)).fetchall()
            total_count = db.execute(
                f"SELECT COUNT(*) AS total_count FROM organization_invitations WHERE {where_sql}",
                tuple(params),
            ).fetchone()["total_count"]
        return page_response("invitations", rows, limit, offset, {"total_count": int(total_count)})

    @bp.post("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/invitations")
    @login_required
    @member_required({"OWNER", "ADMIN"})
    @network_limit("20 per hour")
    def create_organization_invitation(organization_id):
        data = payload()
        raw_email = data.get("email", "")
        raw_role = data.get("member_role", "VIEWER")
        if not isinstance(raw_email, str) or not isinstance(raw_role, str):
            return json_error("Invitation email and member role must be text.")
        email = raw_email.strip().lower()
        role = raw_role.strip().upper()
        if not email or len(email) > 254 or "@" not in email or any(ch.isspace() for ch in email):
            return json_error("Provide a valid invitation email address.")
        if role not in {"ADMIN", "DISPATCHER", "DRIVER", "VIEWER"}:
            return json_error("Select a valid invitation role.")
        try:
            with connect() as db:
                begin_network_write(db)
                actor = lock_organization_member(db, organization_id, {"OWNER", "ADMIN"})
                if not actor:
                    return json_error("Active organization membership is required.", 403)
                organization = db.execute(
                    "SELECT status FROM organizations WHERE id=?", (organization_id,)
                ).fetchone()
                if not organization or organization["status"] != "ACTIVE":
                    return json_error("Only verified organizations can invite members.", 403)
                if actor["member_role"] == "ADMIN" and role == "ADMIN":
                    return json_error("Only the organization owner can invite administrators.", 403)
                existing_user = db.execute(
                    "SELECT id FROM users WHERE lower(email)=?", (email,)
                ).fetchone()
                if existing_user:
                    existing_member = db.execute("""
                        SELECT status FROM organization_members
                        WHERE organization_id=? AND user_id=?
                    """, (organization_id, existing_user["id"])).fetchone()
                    if existing_member:
                        return json_error(
                            "This account already has a membership record; use the member-management flow.",
                            409,
                        )
                now = utc_text()
                expires_at = utc_text(datetime.now(timezone.utc) + timedelta(days=7))
                pending = db.execute("""
                    SELECT id FROM organization_invitations
                    WHERE organization_id=? AND lower(invited_email)=?
                      AND revoked_at IS NULL AND accepted_at IS NULL AND expires_at>?
                    LIMIT 1
                """, (organization_id, email, now)).fetchone()
                if pending:
                    return json_error("A live invitation already exists for this email address.", 409)
                token = secrets.token_urlsafe(32)
                token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
                row = db.execute("""
                    INSERT INTO organization_invitations(
                        organization_id, invited_email, member_role, token_hash,
                        invited_by, created_at, expires_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id
                """, (organization_id, email, role, token_hash, session["user_id"],
                      now, expires_at)).fetchone()
                if record_audit_event:
                    record_audit_event(
                        db, "organization.invitation_created", "organization_invitation", row[0],
                        {"organization_id": organization_id, "invited_email": email,
                         "member_role": role, "expires_at": expires_at},
                    )
        except Exception as exc:
            if is_integrity_conflict(exc):
                return json_error("A matching invitation or membership already exists.", 409)
            app.logger.exception("Organization invitation creation failed")
            return json_error("Organization invitation could not be created.", 500)
        delivery = "Invitation token is available for one-time private sharing."
        response = jsonify({
            "invitation_id": row[0], "email": email, "member_role": role,
            "expires_at": expires_at, "invite_token": token,
            "delivery": delivery,
        })
        response.headers["Cache-Control"] = "no-store, private"
        return response, 201

    @bp.post("/api/network/invitations/accept")
    @login_required
    @network_limit("10 per hour")
    def accept_organization_invitation():
        data = payload()
        token = data.get("invite_token", "")
        if (not isinstance(token, str) or not 32 <= len(token) <= 128
                or not token.isascii()
                or any(ch not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-" for ch in token)):
            return json_error("A valid invitation token is required.")
        token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
        try:
            with connect() as db:
                begin_network_write(db)
                invitation_scope = db.execute("""
                    SELECT organization_id FROM organization_invitations WHERE token_hash=?
                """, (token_hash,)).fetchone()
                if not invitation_scope:
                    return json_error("Invitation is invalid, expired or revoked.", 404)
                if app.config.get("RESCUEIQ_USE_POSTGRES"):
                    db.execute(
                        "SELECT id FROM organizations WHERE id=? FOR UPDATE",
                        (invitation_scope["organization_id"],),
                    ).fetchone()
                lock_clause = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
                invitation = db.execute(f"""
                    SELECT id, organization_id, invited_email, member_role,
                           expires_at, revoked_at, accepted_at
                    FROM organization_invitations
                    WHERE token_hash=?{lock_clause}
                """, (token_hash,)).fetchone()
                now = utc_text()
                if (not invitation or invitation["revoked_at"] is not None
                        or invitation["accepted_at"] is not None
                        or invitation["expires_at"] <= now):
                    return json_error("Invitation is invalid, expired or already used.", 409)
                organization = db.execute(
                    "SELECT status FROM organizations WHERE id=?",
                    (invitation["organization_id"],),
                ).fetchone()
                if not organization or organization["status"] != "ACTIVE":
                    return json_error("This organization is not currently accepting invitations.", 409)
                account = db.execute(
                    "SELECT email FROM users WHERE id=?", (session["user_id"],)
                ).fetchone()
                if not account or account["email"].strip().lower() != invitation["invited_email"].lower():
                    return json_error("This invitation was issued to a different account email.", 403)
                membership_lock = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
                membership = db.execute(f"""
                    SELECT member_role, status FROM organization_members
                    WHERE organization_id=? AND user_id=?{membership_lock}
                """, (invitation["organization_id"], session["user_id"])).fetchone()
                if membership and membership["status"] == "ACTIVE":
                    return json_error("This account is already an active organization member.", 409)
                if membership and membership["status"] != "REVOKED":
                    return json_error("This membership is suspended and cannot be reactivated by an invitation.", 409)
                if membership:
                    activated = db.execute("""
                        UPDATE organization_members
                        SET member_role=?, status='ACTIVE', organization_suspension_restore=0
                        WHERE organization_id=? AND user_id=? AND status='REVOKED'
                    """, (invitation["member_role"], invitation["organization_id"], session["user_id"]))
                    if activated.rowcount != 1:
                        return json_error("Membership changed concurrently. Retry the invitation.", 409)
                else:
                    db.execute("""
                        INSERT INTO organization_members(
                            organization_id, user_id, member_role, status, created_at
                        ) VALUES (?, ?, ?, 'ACTIVE', ?)
                    """, (invitation["organization_id"], session["user_id"],
                          invitation["member_role"], now))
                accepted = db.execute("""
                    UPDATE organization_invitations
                    SET accepted_at=?, accepted_by=?
                    WHERE id=? AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at>?
                """, (now, session["user_id"], invitation["id"], now))
                if accepted.rowcount != 1:
                    raise InvitationAcceptanceConflict()
                if record_audit_event:
                    record_audit_event(
                        db, "organization.invitation_accepted", "organization_invitation",
                        invitation["id"],
                        {"organization_id": invitation["organization_id"],
                         "user_id": session["user_id"], "member_role": invitation["member_role"]},
                    )
        except InvitationAcceptanceConflict:
            return json_error("Invitation changed while being accepted. Retry.", 409)
        except Exception as exc:
            if is_integrity_conflict(exc):
                return json_error("Invitation acceptance conflicted with an existing membership.", 409)
            app.logger.exception("Organization invitation acceptance failed")
            return json_error("Organization invitation could not be accepted.", 500)
        return jsonify({
            "organization_id": invitation["organization_id"],
            "member_role": invitation["member_role"], "status": "ACTIVE",
        }), 200

    @bp.delete("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/invitations/<int(min=1,max=9223372036854775807):invitation_id>")
    @login_required
    @member_required({"OWNER", "ADMIN"})
    @network_limit("60 per hour")
    def revoke_organization_invitation(organization_id, invitation_id):
        with connect() as db:
            begin_network_write(db)
            actor = lock_organization_member(db, organization_id, {"OWNER", "ADMIN"})
            if not actor:
                return json_error("Active organization membership is required.", 403)
            lock_clause = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
            invitation = db.execute(f"""
                SELECT invited_email, member_role, revoked_at, accepted_at
                FROM organization_invitations
                WHERE id=? AND organization_id=?{lock_clause}
            """, (invitation_id, organization_id)).fetchone()
            if not invitation:
                return json_error("Organization invitation not found.", 404)
            if actor["member_role"] == "ADMIN" and invitation["member_role"] == "ADMIN":
                return json_error("Only the organization owner can revoke administrator invitations.", 403)
            if invitation["accepted_at"] is not None:
                return json_error("An accepted invitation cannot be revoked; revoke the membership instead.", 409)
            if invitation["revoked_at"] is not None:
                return jsonify({"invitation_id": invitation_id, "status": "REVOKED"}), 200
            revoked = db.execute("""
                UPDATE organization_invitations SET revoked_at=?
                WHERE id=? AND organization_id=? AND accepted_at IS NULL AND revoked_at IS NULL
            """, (utc_text(), invitation_id, organization_id))
            if revoked.rowcount != 1:
                return json_error("Invitation changed concurrently. Refresh and retry.", 409)
            if record_audit_event:
                record_audit_event(
                    db, "organization.invitation_revoked", "organization_invitation", invitation_id,
                    {"organization_id": organization_id, "invited_email": invitation["invited_email"],
                     "member_role": invitation["member_role"]},
                )
        return jsonify({"invitation_id": invitation_id, "status": "REVOKED"})

    @bp.post("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/units")
    @login_required
    @member_required({"OWNER", "ADMIN", "DISPATCHER"})
    @network_limit("30 per hour")
    def create_unit(organization_id):
        data = payload()
        raw_name = data.get("unit_name", "")
        raw_kind = data.get("unit_type", "")
        raw_code = data.get("registration_code", "")
        if not all(isinstance(value, str) for value in (raw_name, raw_kind, raw_code)):
            return json_error("Unit name, type and registration code must be text.")
        name = raw_name.strip()
        kind = raw_kind.strip().upper()
        code = raw_code.strip()
        if len(code) > 100:
            return json_error("Registration code must not exceed 100 characters.")
        if not name or len(name) > 120 or kind not in unit_types:
            return json_error("Provide a valid unit name and unit type.")
        try:
            with connect() as db:
                begin_network_write(db)
                actor = lock_organization_member(
                    db, organization_id, {"OWNER", "ADMIN", "DISPATCHER"}
                )
                if not actor:
                    return json_error("Active organization membership is required to register response units.", 403)
                row = db.execute("""
                    INSERT INTO organization_units(
                        organization_id, unit_name, unit_type, registration_code,
                        availability, created_at
                    ) VALUES (?, ?, ?, ?, 'OFFLINE', ?) RETURNING id
                """, (organization_id, name, kind, code or None, utc_text())).fetchone()
                if record_audit_event:
                    record_audit_event(db, "organization.unit_created", "organization_unit", row[0],
                                       {"organization_id": organization_id, "unit_type": kind})
        except Exception as exc:
            if is_integrity_conflict(exc):
                return json_error("A unit with that registration already exists.", 409)
            app.logger.exception("Organization response-unit creation failed")
            return json_error("Response unit could not be saved.", 500)
        return jsonify({"unit_id": row[0], "availability": "OFFLINE"}), 201

    @bp.get("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/units")
    @login_required
    @member_required()
    @network_limit("120 per minute", methods=("GET",))
    def list_units(organization_id):
        page = page_window()
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        raw_search = request.args.get("q", "")
        if not isinstance(raw_search, str) or len(raw_search) > 200:
            return json_error("Unit search must be 200 characters or fewer.")
        search = raw_search.strip().lower()
        unit_type = request.args.get("unit_type", "ALL").strip().upper()
        availability = request.args.get("availability", "ALL").strip().upper()
        if unit_type not in {"ALL", *unit_types}:
            return json_error("Select a valid response unit type.")
        if availability not in {"ALL", "AVAILABLE", "BUSY", "OFFLINE", "MAINTENANCE"}:
            return json_error("Select a valid unit availability filter.")
        where = ["organization_id=?"]
        params = [organization_id]
        if search:
            pattern = f"%{search}%"
            where.append("(LOWER(unit_name) LIKE ? OR LOWER(COALESCE(registration_code, '')) LIKE ? OR LOWER(unit_type) LIKE ?)")
            params.extend((pattern, pattern, pattern))
        if unit_type != "ALL":
            where.append("unit_type=?")
            params.append(unit_type)
        if availability != "ALL":
            where.append("availability=?")
            params.append(availability)
        where_sql = " AND ".join(where)
        with connect() as db:
            rows = db.execute(f"""
                SELECT id, CAST(id AS TEXT) AS id_string,
                       unit_name, unit_type, registration_code, latitude,
                       longitude, availability, last_seen_at, created_at
                FROM organization_units WHERE {where_sql}
                ORDER BY unit_name, id LIMIT ? OFFSET ?
            """, (*params, limit + 1, offset)).fetchall()
            total_count = db.execute(
                f"SELECT COUNT(*) AS total_count FROM organization_units WHERE {where_sql}",
                tuple(params),
            ).fetchone()["total_count"]
        return page_response("units", rows, limit, offset, {"total_count": int(total_count)})

    @bp.post("/api/network/units/<int(min=1,max=9223372036854775807):unit_id>/location")
    @login_required
    @network_limit("120 per minute")
    def update_unit_location(unit_id):
        data = payload()
        raw_latitude = data.get("latitude")
        raw_longitude = data.get("longitude")
        raw_accuracy = data.get("accuracy", 0)
        if any(isinstance(value, bool) for value in (raw_latitude, raw_longitude, raw_accuracy)):
            return json_error("Valid latitude and longitude are required.")
        try:
            latitude = float(raw_latitude)
            longitude = float(raw_longitude)
            accuracy = float(raw_accuracy)
        except (TypeError, ValueError):
            return json_error("Valid latitude and longitude are required.")
        if not (math.isfinite(latitude) and math.isfinite(longitude)
                and -90 <= latitude <= 90 and -180 <= longitude <= 180
                and math.isfinite(accuracy) and 0 <= accuracy <= 500):
            return json_error("GPS coordinates or accuracy are outside valid bounds.")
        stamp = utc_text()
        with connect() as db:
            begin_network_write(db)
            unit = lock_organization_unit(db, unit_id)
            if not unit or not lock_organization_member(
                db, unit["organization_id"], {"OWNER", "ADMIN", "DISPATCHER", "DRIVER"}
            ):
                return json_error("You cannot update this response unit.", 403)
            updated = db.execute("""
                UPDATE organization_units SET latitude=?, longitude=?, last_seen_at=?
                WHERE id=? AND organization_id=? AND EXISTS (
                    SELECT 1 FROM organizations o
                    WHERE o.id=organization_units.organization_id AND o.status='ACTIVE'
                )
            """, (latitude, longitude, stamp, unit_id, unit["organization_id"]))
            if updated.rowcount != 1:
                return json_error("Organization or response-unit status changed during GPS update. Refresh and try again.", 409)
            db.execute("""
                INSERT INTO vehicle_location_history(unit_id, latitude, longitude, accuracy, recorded_at)
                VALUES (?, ?, ?, ?, ?)
            """, (unit_id, latitude, longitude, accuracy, stamp))
            # Keep telemetry history bounded per unit.
            db.execute("""
                DELETE FROM vehicle_location_history
                WHERE unit_id=? AND id NOT IN (
                    SELECT id FROM vehicle_location_history
                    WHERE unit_id=? ORDER BY id DESC LIMIT ?
                )
            """, (unit_id, unit_id, MAX_LOCATION_HISTORY_PER_UNIT))
        return jsonify({"unit_id": unit_id, "availability": unit["availability"], "recorded_at": stamp})

    @bp.post("/api/network/units/<int(min=1,max=9223372036854775807):unit_id>/devices")
    @login_required
    @network_limit("10 per hour")
    def enroll_unit_device(unit_id):
        data = payload()
        raw_device_name = data.get("device_name", "")
        if not isinstance(raw_device_name, str):
            return json_error("Device name must be text.")
        device_name = raw_device_name.strip()
        if not device_name or len(device_name) > 100:
            return json_error("A device name between 1 and 100 characters is required.")
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        stamp = utc_text()
        with connect() as db:
            begin_network_write(db)
            unit = lock_organization_unit(db, unit_id)
            if not unit:
                return json_error("Response unit not found.", 404)
            if not lock_organization_member(
                db, unit["organization_id"], {"OWNER", "ADMIN", "DISPATCHER"}
            ):
                return json_error("You cannot enroll a device for this response unit.", 403)
            created = db.execute("""
                INSERT INTO organization_unit_devices(
                    unit_id, device_name, token_hash, status, created_by, created_at
                ) VALUES (?, ?, ?, 'ACTIVE', ?, ?) RETURNING id
            """, (unit_id, device_name, token_hash, session["user_id"], stamp)).fetchone()
            device_id = created[0]
            if record_audit_event:
                record_audit_event(db, "organization.unit_device_enrolled", "organization_unit_device",
                                   device_id, {"unit_id": unit_id, "device_name": device_name})
        response = jsonify({"device_id": device_id, "device_name": device_name,
                            "status": "ACTIVE", "device_token": token,
                            "warning": "Copy this token now. It cannot be retrieved again."})
        # Device credentials are disclosed exactly once; prevent browser or
        # intermediary caches from retaining the enrollment response.
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        return response, 201

    @bp.get("/api/network/units/<int(min=1,max=9223372036854775807):unit_id>/devices")
    @login_required
    @network_limit("60 per minute", methods=("GET",))
    def list_unit_devices(unit_id):
        page = page_window()
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        raw_search = request.args.get("q", "")
        if not isinstance(raw_search, str) or len(raw_search) > 200:
            return json_error("Device search must be 200 characters or fewer.")
        search = raw_search.strip().lower()
        status_filter = request.args.get("status", "ALL").strip().upper()
        if status_filter not in {"ALL", "ACTIVE", "REVOKED"}:
            return json_error("Select a valid device status filter.")
        where = ["unit_id=?"]
        params = [unit_id]
        if search:
            pattern = f"%{search}%"
            where.append("LOWER(device_name) LIKE ?")
            params.append(pattern)
        if status_filter != "ALL":
            where.append("status=?")
            params.append(status_filter)
        where_sql = " AND ".join(where)
        with connect() as db:
            unit = db.execute(
                "SELECT id, organization_id FROM organization_units WHERE id=?", (unit_id,)
            ).fetchone()
            if not unit:
                return json_error("Response unit not found.", 404)
            if not organization_member(
                unit["organization_id"], {"OWNER", "ADMIN", "DISPATCHER"}, db=db
            ):
                return json_error("You cannot view device credentials for this response unit.", 403)
            rows = db.execute(f"""
                SELECT id, CAST(id AS TEXT) AS id_string,
                       device_name, status, created_at, last_seen_at, revoked_at, last_sequence
                FROM organization_unit_devices WHERE {where_sql}
                ORDER BY id DESC LIMIT ? OFFSET ?
            """, (*params, limit + 1, offset)).fetchall()
            total_count = db.execute(
                f"SELECT COUNT(*) AS total_count FROM organization_unit_devices WHERE {where_sql}",
                tuple(params),
            ).fetchone()["total_count"]
        response = page_response("devices", rows, limit, offset, {"total_count": int(total_count)})
        # Device inventory contains operational identifiers and activity
        # timestamps; authenticated responses must not be retained by caches.
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        return response

    @bp.patch("/api/network/devices/<int(min=1,max=9223372036854775807):device_id>")
    @login_required
    @network_limit("30 per minute")
    def update_unit_device(device_id):
        """Update the operator-facing name of an enrolled field device."""
        data = payload()
        raw_device_name = data.get("device_name", "")
        if not isinstance(raw_device_name, str):
            return json_error("Device name must be text.")
        device_name = raw_device_name.strip()
        if not device_name or len(device_name) > 100:
            return json_error("A device name between 1 and 100 characters is required.")
        with connect() as db:
            begin_network_write(db)
            if not lock_device_scope(db, device_id):
                return json_error("Device not found.", 404)
            device = db.execute("""
                SELECT d.id, d.unit_id, d.status, u.organization_id,
                       o.status AS organization_status
                FROM organization_unit_devices d
                JOIN organization_units u ON u.id=d.unit_id
                JOIN organizations o ON o.id=u.organization_id
                WHERE d.id=?
            """, (device_id,)).fetchone()
            if not device:
                return json_error("Device not found.", 404)
            if not organization_member(
                device["organization_id"], {"OWNER", "ADMIN", "DISPATCHER"},
                db=db, require_active_org=False,
            ):
                return json_error("You cannot update this device.", 403)
            if device["status"] != "ACTIVE":
                return json_error("Only an active device can be updated.", 409)
            if device["organization_status"] != "ACTIVE":
                return json_error("Devices cannot be updated while the organization is inactive.", 409)
            updated = db.execute("""
                UPDATE organization_unit_devices
                SET device_name=?
                WHERE id=? AND status='ACTIVE'
            """, (device_name, device_id))
            if updated.rowcount != 1:
                return json_error("Device changed during update; retry.", 409)
            if record_audit_event:
                record_audit_event(
                    db, "organization.unit_device_renamed",
                    "organization_unit_device", device_id,
                    {"unit_id": device["unit_id"], "device_name": device_name},
                )
        response = jsonify({"device_id": device_id, "device_name": device_name, "status": "ACTIVE"})
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        return response

    @bp.post("/api/network/devices/<int(min=1,max=9223372036854775807):device_id>/rotate-token")
    @login_required
    @network_limit("10 per hour")
    def rotate_unit_device_token(device_id):
        """Replace a device bearer token and disclose the replacement once."""
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        stamp = utc_text()
        with connect() as db:
            begin_network_write(db)
            if not lock_device_scope(db, device_id):
                return json_error("Device not found.", 404)
            device = db.execute("""
                SELECT d.id, d.unit_id, d.status, d.last_sequence,
                       u.organization_id, o.status AS organization_status
                FROM organization_unit_devices d
                JOIN organization_units u ON u.id=d.unit_id
                JOIN organizations o ON o.id=u.organization_id
                WHERE d.id=?
            """, (device_id,)).fetchone()
            if not device:
                return json_error("Device not found.", 404)
            if not organization_member(
                device["organization_id"], {"OWNER", "ADMIN", "DISPATCHER"},
                db=db, require_active_org=False,
            ):
                return json_error("You cannot rotate this device credential.", 403)
            if device["status"] != "ACTIVE":
                return json_error("Only an active device credential can be rotated.", 409)
            if device["organization_status"] != "ACTIVE":
                return json_error("Device credentials cannot be rotated while the organization is inactive.", 409)
            updated = db.execute("""
                UPDATE organization_unit_devices
                SET token_hash=?
                WHERE id=? AND status='ACTIVE'
            """, (token_hash, device_id))
            if updated.rowcount != 1:
                return json_error("Device credential changed during rotation; retry.", 409)
            if record_audit_event:
                record_audit_event(
                    db, "organization.unit_device_token_rotated",
                    "organization_unit_device", device_id,
                    {"unit_id": device["unit_id"], "last_sequence_preserved": device["last_sequence"]},
                )
        response = jsonify({
            "device_id": device_id,
            "device_token": token,
            "status": "ACTIVE",
            "last_sequence": device["last_sequence"],
            "warning": "Copy this replacement token now. The previous token is invalid and this token cannot be retrieved again.",
        })
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        return response

    @bp.delete("/api/network/devices/<int(min=1,max=9223372036854775807):device_id>")
    @login_required
    @network_limit("30 per minute")
    def revoke_unit_device(device_id):
        stamp = utc_text()
        with connect() as db:
            begin_network_write(db)
            if not lock_device_scope(db, device_id):
                return json_error("Device not found.", 404)
            device = db.execute("""
                SELECT d.id, d.unit_id, u.organization_id, d.status,
                       o.status AS organization_status
                FROM organization_unit_devices d
                JOIN organization_units u ON u.id=d.unit_id
                JOIN organizations o ON o.id=u.organization_id
                WHERE d.id=?
            """, (device_id,)).fetchone()
            if not device:
                return json_error("Device not found.", 404)
            member = db.execute("""
                SELECT m.member_role, m.status, m.organization_suspension_restore,
                       o.status AS organization_status
                FROM organization_members m
                JOIN organizations o ON o.id=m.organization_id
                WHERE m.organization_id=? AND m.user_id=?
            """, (device["organization_id"], session.get("user_id"))).fetchone()
            can_revoke_while_suspended = bool(
                member
                and member["organization_status"] == "SUSPENDED"
                and member["status"] == "SUSPENDED"
                and member["organization_suspension_restore"] == 1
            )
            can_revoke_while_active = bool(
                member
                and member["organization_status"] == "ACTIVE"
                and member["status"] == "ACTIVE"
            )
            if (not member
                    or member["member_role"] not in {"OWNER", "ADMIN", "DISPATCHER"}
                    or not (can_revoke_while_active or can_revoke_while_suspended)):
                return json_error("Only an active operator, or an operator suspended with the organization, can revoke this device.", 403)
            if device["status"] == "REVOKED":
                response = jsonify({"device_id": device_id, "status": "REVOKED"})
                response.headers["Cache-Control"] = "no-store, private"
                response.headers["Pragma"] = "no-cache"
                return response
            updated = db.execute("""
                UPDATE organization_unit_devices
                SET status='REVOKED', revoked_at=?
                WHERE id=? AND status='ACTIVE'
            """, (stamp, device_id))
            if updated.rowcount != 1:
                return json_error("Device credential changed during revocation; retry.", 409)
            if record_audit_event:
                record_audit_event(db, "organization.unit_device_revoked", "organization_unit_device",
                                   device_id, {"unit_id": device["unit_id"]})
        response = jsonify({"device_id": device_id, "status": "REVOKED"})
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        return response

    def device_location_update(device_id):
        authorization = request.headers.get("Authorization", "")
        scheme, _, supplied_token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not supplied_token or len(supplied_token) > 200:
            return json_error("A valid device bearer token is required.", 401)
        token_hash = hashlib.sha256(supplied_token.encode("utf-8")).hexdigest()
        data = payload()
        raw_sequence = data.get("sequence")
        # Sequence numbers must be exact integers. int(1.5) silently truncates,
        # and bool is an int subclass in Python, so reject both explicitly.
        if isinstance(raw_sequence, bool) or not (
                isinstance(raw_sequence, int)
                or (isinstance(raw_sequence, str) and raw_sequence.isascii()
                    and raw_sequence.isdecimal() and len(raw_sequence) <= 19)):
            return json_error("Valid coordinates, accuracy and integer sequence are required.")
        raw_latitude = data.get("latitude")
        raw_longitude = data.get("longitude")
        raw_accuracy = data.get("accuracy", 0)
        if any(isinstance(value, bool) for value in (raw_latitude, raw_longitude, raw_accuracy)):
            return json_error("Valid coordinates, accuracy and integer sequence are required.")
        try:
            latitude = float(raw_latitude)
            longitude = float(raw_longitude)
            accuracy = float(raw_accuracy)
            sequence = int(raw_sequence)
        except (TypeError, ValueError):
            return json_error("Valid coordinates, accuracy and integer sequence are required.")
        if not (math.isfinite(latitude) and math.isfinite(longitude)
                and -90 <= latitude <= 90 and -180 <= longitude <= 180
                and math.isfinite(accuracy) and 0 <= accuracy <= 500
                and 0 < sequence <= 9223372036854775807):
            return json_error("GPS values or sequence are outside valid bounds.")
        recorded_at = utc_text()
        raw_recorded_at = data.get("recorded_at")
        if raw_recorded_at is not None:
            if not isinstance(raw_recorded_at, str) or len(raw_recorded_at) > 64:
                return json_error("recorded_at must be a valid ISO-8601 timestamp.")
            try:
                parsed = datetime.fromisoformat(raw_recorded_at.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                parsed = parsed.astimezone(timezone.utc)
                now = datetime.now(timezone.utc)
                if parsed > now + timedelta(minutes=5) or parsed < now - timedelta(days=7):
                    return json_error("Queued telemetry must be no more than seven days old or five minutes in the future.")
                recorded_at = utc_text(parsed)
            except (TypeError, ValueError):
                return json_error("recorded_at must be a valid ISO-8601 timestamp.")
        # Hash the client-supplied capture time, not the server receive time.
        # This keeps retries idempotent when recorded_at is omitted.
        hash_recorded_at = recorded_at if raw_recorded_at is not None else ""
        payload_fingerprint = (
            struct.pack("!ddd", latitude, longitude, accuracy)
            + b"\\0" + hash_recorded_at.encode("utf-8")
        )
        payload_hash = hashlib.sha256(payload_fingerprint).hexdigest()
        with connect() as db:
            begin_network_write(db)
            set_device_rls_context(db, token_hash)
            if not lock_device_scope(db, device_id, token_hash):
                return json_error("Device credential is invalid or revoked.", 401)
            device = db.execute("""
                SELECT d.id, d.unit_id, d.status, d.last_sequence,
                       u.availability, u.last_seen_at, o.status AS organization_status
                FROM organization_unit_devices d
                JOIN organization_units u ON u.id=d.unit_id
                JOIN organizations o ON o.id=u.organization_id
                WHERE d.id=? AND d.token_hash=?
            """, (device_id, token_hash)).fetchone()
            if not device or device["status"] != "ACTIVE":
                return json_error("Device credential is invalid or revoked.", 401)
            if device["organization_status"] != "ACTIVE":
                return json_error("Device telemetry is disabled while the organization is not active.", 403)
            if sequence <= device["last_sequence"]:
                receipt = db.execute("""
                    SELECT payload_hash, recorded_at, updated_current_location
                    FROM organization_device_telemetry_receipts
                    WHERE device_id=? AND sequence=?
                """, (device_id, sequence)).fetchone()
                if receipt and receipt["payload_hash"] == payload_hash:
                    response = jsonify({
                        "device_id": device_id, "unit_id": device["unit_id"],
                        "sequence": sequence, "stored": True, "duplicate": True,
                        "updated_current_location": bool(receipt["updated_current_location"]),
                        "recorded_at": receipt["recorded_at"],
                    })
                    response.headers["Cache-Control"] = "no-store, private"
                    response.headers["Pragma"] = "no-cache"
                    return response
                return json_error("Telemetry sequence was already received with different data or is out of order.", 409)
            sequence_update = db.execute("""
                UPDATE organization_unit_devices
                SET last_sequence=?, last_seen_at=?
                WHERE id=? AND status='ACTIVE' AND last_sequence < ?
            """, (sequence, utc_text(), device_id, sequence))
            if sequence_update.rowcount != 1:
                return json_error("Telemetry sequence was already received or is out of order.", 409)
            db.execute("""
                INSERT INTO vehicle_location_history(unit_id, latitude, longitude, accuracy, recorded_at)
                VALUES (?, ?, ?, ?, ?)
            """, (device["unit_id"], latitude, longitude, accuracy, recorded_at))
            is_current = not device["last_seen_at"] or recorded_at >= device["last_seen_at"]
            if is_current:
                location_update = db.execute("""
                    UPDATE organization_units
                    SET latitude=?, longitude=?, last_seen_at=?
                    WHERE id=? AND (last_seen_at IS NULL OR last_seen_at <= ?)
                """, (latitude, longitude, recorded_at, device["unit_id"], recorded_at))
                # Another device may have committed a newer fix after our read.
                # Only acknowledge this point as current when the guarded update wins.
                is_current = location_update.rowcount == 1
            # Persist the idempotency receipt in the same transaction as the
            # sequence watermark and location history so exact retries can be
            # acknowledged safely.
            db.execute("""
                INSERT INTO organization_device_telemetry_receipts(
                    device_id, sequence, payload_hash, recorded_at,
                    updated_current_location, received_at
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (device_id, sequence, payload_hash, recorded_at, int(is_current), utc_text()))
            # Keep only the newest receipts per device. Older sequences remain
            # rejected by last_sequence even after their receipt is pruned.
            db.execute("""
                DELETE FROM organization_device_telemetry_receipts
                WHERE device_id=? AND id NOT IN (
                    SELECT id FROM organization_device_telemetry_receipts
                    WHERE device_id=? ORDER BY sequence DESC LIMIT ?
                )
            """, (device_id, device_id, MAX_TELEMETRY_RECEIPTS_PER_DEVICE))
            db.execute("""
                DELETE FROM vehicle_location_history
                WHERE unit_id=? AND id NOT IN (
                    SELECT id FROM vehicle_location_history
                    WHERE unit_id=? ORDER BY id DESC LIMIT ?
                )
            """, (device["unit_id"], device["unit_id"], MAX_LOCATION_HISTORY_PER_UNIT))
        response = jsonify({"device_id": device_id, "unit_id": device["unit_id"],
                            "sequence": sequence, "stored": True,
                            "updated_current_location": is_current, "recorded_at": recorded_at})
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        return response

    @bp.post("/api/network/devices/<int(min=1,max=9223372036854775807):device_id>/locations/batch")
    @network_limit("30 per minute", key_func=device_rate_limit_key)
    def device_location_batch(device_id):
        """Accept an ordered, bounded offline telemetry batch atomically."""
        authorization = request.headers.get("Authorization", "")
        scheme, _, supplied_token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not supplied_token or len(supplied_token) > 200:
            return json_error("A valid device bearer token is required.", 401)
        token_hash = hashlib.sha256(supplied_token.encode("utf-8")).hexdigest()
        data = payload()
        locations = data.get("locations")
        if not isinstance(locations, list) or not 1 <= len(locations) <= 100:
            return json_error("locations must contain between 1 and 100 telemetry points.")

        prepared = []
        previous_sequence = 0
        now = datetime.now(timezone.utc)
        if len(locations) > 100:
            return json_error("Telemetry batch exceeds the maximum of 100 points.")
        for point in locations:
            if not isinstance(point, dict):
                return json_error("Every telemetry point must be an object.")
            raw_sequence = point.get("sequence")
            if isinstance(raw_sequence, bool) or not (
                    isinstance(raw_sequence, int)
                    or (isinstance(raw_sequence, str) and raw_sequence.isascii()
                        and raw_sequence.isdecimal() and len(raw_sequence) <= 19)):
                return json_error("Every point requires an exact positive integer sequence.")
            raw_latitude = point.get("latitude")
            raw_longitude = point.get("longitude")
            raw_accuracy = point.get("accuracy", 0)
            if any(isinstance(value, bool) for value in (raw_latitude, raw_longitude, raw_accuracy)):
                return json_error("Every point requires valid GPS values and sequence.")
            try:
                latitude = float(raw_latitude)
                longitude = float(raw_longitude)
                accuracy = float(raw_accuracy)
                sequence = int(raw_sequence)
            except (TypeError, ValueError):
                return json_error("Every point requires valid GPS values and sequence.")
            if not (math.isfinite(latitude) and math.isfinite(longitude)
                    and -90 <= latitude <= 90 and -180 <= longitude <= 180
                    and math.isfinite(accuracy) and 0 <= accuracy <= 500
                    and 0 < sequence <= 9223372036854775807):
                return json_error("GPS values or sequence are outside valid bounds.")
            if sequence <= previous_sequence:
                return json_error("Batch sequences must be strictly increasing.")
            previous_sequence = sequence
            recorded_at = utc_text()
            raw_recorded_at = point.get("recorded_at")
            if raw_recorded_at is not None:
                if not isinstance(raw_recorded_at, str) or len(raw_recorded_at) > 64:
                    return json_error("recorded_at must be a valid ISO-8601 timestamp.")
                try:
                    parsed = datetime.fromisoformat(raw_recorded_at.replace("Z", "+00:00"))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    parsed = parsed.astimezone(timezone.utc)
                    if parsed > now + timedelta(minutes=5) or parsed < now - timedelta(days=7):
                        return json_error("Queued telemetry must be no more than seven days old or five minutes in the future.")
                    recorded_at = utc_text(parsed)
                except (TypeError, ValueError):
                    return json_error("recorded_at must be a valid ISO-8601 timestamp.")
            # Omitted capture times use a stable hash marker so a lost-response
            # retry remains idempotent despite a different server receive time.
            hash_recorded_at = recorded_at if raw_recorded_at is not None else ""
            payload_fingerprint = (
                struct.pack("!ddd", latitude, longitude, accuracy)
                + b"\\0" + hash_recorded_at.encode("utf-8")
            )
            payload_hash = hashlib.sha256(payload_fingerprint).hexdigest()
            prepared.append((sequence, latitude, longitude, accuracy, recorded_at, payload_hash))

        with connect() as db:
            begin_network_write(db)
            set_device_rls_context(db, token_hash)
            if not lock_device_scope(db, device_id, token_hash):
                return json_error("Device credential is invalid or revoked.", 401)
            device = db.execute("""
                SELECT d.id, d.unit_id, d.status, d.last_sequence,
                       u.last_seen_at, o.status AS organization_status
                FROM organization_unit_devices d
                JOIN organization_units u ON u.id=d.unit_id
                JOIN organizations o ON o.id=u.organization_id
                WHERE d.id=? AND d.token_hash=?
            """, (device_id, token_hash)).fetchone()
            if not device or device["status"] != "ACTIVE":
                return json_error("Device credential is invalid or revoked.", 401)
            if device["organization_status"] != "ACTIVE":
                return json_error("Device telemetry is disabled while the organization is not active.", 403)

            watermark = device["last_sequence"]
            new_points = []
            results = []
            for sequence, latitude, longitude, accuracy, recorded_at, payload_hash in prepared:
                if sequence <= watermark:
                    receipt = db.execute("""
                        SELECT payload_hash, recorded_at, updated_current_location
                        FROM organization_device_telemetry_receipts
                        WHERE device_id=? AND sequence=?
                    """, (device_id, sequence)).fetchone()
                    if not receipt or receipt["payload_hash"] != payload_hash:
                        return json_error("A batch sequence conflicts with received telemetry or is outside the retry window.", 409)
                    results.append({
                        "sequence": sequence, "duplicate": True,
                        "updated_current_location": bool(receipt["updated_current_location"]),
                        "recorded_at": receipt["recorded_at"],
                    })
                else:
                    watermark = sequence
                    new_points.append((sequence, latitude, longitude, accuracy, recorded_at, payload_hash))

            if new_points:
                updated = db.execute("""
                    UPDATE organization_unit_devices SET last_sequence=?, last_seen_at=?
                    WHERE id=? AND status='ACTIVE' AND last_sequence=?
                """, (watermark, utc_text(), device_id, device["last_sequence"]))
                if updated.rowcount != 1:
                    return json_error("Device telemetry changed concurrently; retry the batch.", 409)

            current_seen = device["last_seen_at"]
            for sequence, latitude, longitude, accuracy, recorded_at, payload_hash in new_points:
                db.execute("""
                    INSERT INTO vehicle_location_history(unit_id, latitude, longitude, accuracy, recorded_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (device["unit_id"], latitude, longitude, accuracy, recorded_at))
                is_current = not current_seen or recorded_at >= current_seen
                if is_current:
                    location_update = db.execute("""
                        UPDATE organization_units
                        SET latitude=?, longitude=?, last_seen_at=?
                        WHERE id=? AND (last_seen_at IS NULL OR last_seen_at <= ?)
                    """, (latitude, longitude, recorded_at, device["unit_id"], recorded_at))
                    # A concurrent device can advance the unit watermark between
                    # this batch's initial read and its update.
                    is_current = location_update.rowcount == 1
                    if is_current:
                        current_seen = recorded_at
                db.execute("""
                    INSERT INTO organization_device_telemetry_receipts(
                        device_id, sequence, payload_hash, recorded_at,
                        updated_current_location, received_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                """, (device_id, sequence, payload_hash, recorded_at, int(is_current), utc_text()))
                results.append({
                    "sequence": sequence, "duplicate": False,
                    "updated_current_location": is_current, "recorded_at": recorded_at,
                })

            if new_points:
                db.execute("""
                    DELETE FROM organization_device_telemetry_receipts
                    WHERE device_id=? AND id NOT IN (
                        SELECT id FROM organization_device_telemetry_receipts
                        WHERE device_id=? ORDER BY sequence DESC LIMIT ?
                    )
                """, (device_id, device_id, MAX_TELEMETRY_RECEIPTS_PER_DEVICE))
                db.execute("""
                    DELETE FROM vehicle_location_history
                    WHERE unit_id=? AND id NOT IN (
                        SELECT id FROM vehicle_location_history
                        WHERE unit_id=? ORDER BY id DESC LIMIT ?
                    )
                """, (device["unit_id"], device["unit_id"], MAX_LOCATION_HISTORY_PER_UNIT))

        response = jsonify({
            "device_id": device_id, "unit_id": device["unit_id"],
            "stored_count": len(new_points),
            "duplicate_count": len(prepared) - len(new_points),
            "last_sequence": watermark, "results": results,
        })
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        return response

    @bp.get("/api/network/devices/<int(min=1,max=9223372036854775807):device_id>/status")
    @network_limit("180 per minute", methods=("GET",), key_func=device_rate_limit_key)
    def device_telemetry_status(device_id):
        authorization = request.headers.get("Authorization", "")
        scheme, _, supplied_token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not supplied_token or len(supplied_token) > 200:
            return json_error("A valid device bearer token is required.", 401)
        token_hash = hashlib.sha256(supplied_token.encode("utf-8")).hexdigest()
        with connect() as db:
            device = db.execute("""
                SELECT d.id, d.unit_id, d.status, d.last_sequence, d.last_seen_at,
                       d.revoked_at, u.availability, u.last_seen_at AS unit_last_seen_at,
                       o.status AS organization_status
                FROM organization_unit_devices d
                JOIN organization_units u ON u.id=d.unit_id
                JOIN organizations o ON o.id=u.organization_id
                WHERE d.id=? AND d.token_hash=?
            """, (device_id, token_hash)).fetchone()
            if not device or device["status"] != "ACTIVE" or device["revoked_at"]:
                return json_error("Device credential is invalid or revoked.", 401)
            if device["organization_status"] != "ACTIVE":
                return json_error("Device telemetry is disabled while the organization is not active.", 403)
        response = jsonify({
            "device_id": device["id"],
            "unit_id": device["unit_id"],
            "status": device["status"],
            "revoked": device["status"] == "REVOKED",
            "last_sequence": device["last_sequence"],
            "device_last_seen_at": device["last_seen_at"],
            "unit_availability": device["availability"],
            "unit_last_seen_at": device["unit_last_seen_at"],
        })
        # Reconciliation clients must read the current server watermark rather
        # than a cached response from an earlier sync.
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        return response

    @bp.post("/api/network/devices/<int(min=1,max=9223372036854775807):device_id>/heartbeat")
    @network_limit("180 per minute", key_func=device_rate_limit_key)
    def device_heartbeat(device_id):
        """Authenticate a field device and acknowledge its sync watermark."""
        authorization = request.headers.get("Authorization", "")
        scheme, _, supplied_token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not supplied_token or len(supplied_token) > 200:
            return json_error("A valid device bearer token is required.", 401)
        token_hash = hashlib.sha256(supplied_token.encode("utf-8")).hexdigest()
        now = utc_text()
        with connect() as db:
            begin_network_write(db)
            if not lock_device_scope(db, device_id, token_hash):
                return json_error("Device credential is invalid or revoked.", 401)
            # Match telemetry writes: serialize heartbeat with credential
            # revocation and organization suspension on PostgreSQL. SQLite's
            # write transaction already serializes the update.
            device = db.execute("""
                SELECT d.id, d.unit_id, d.status, d.last_sequence,
                       u.availability, o.status AS organization_status
                FROM organization_unit_devices d
                JOIN organization_units u ON u.id=d.unit_id
                JOIN organizations o ON o.id=u.organization_id
                WHERE d.id=? AND d.token_hash=?
            """, (device_id, token_hash)).fetchone()
            if not device or device["status"] != "ACTIVE":
                return json_error("Device credential is invalid or revoked.", 401)
            if device["organization_status"] != "ACTIVE":
                return json_error("Device telemetry is disabled while the organization is not active.", 403)
            updated = db.execute("""
                UPDATE organization_unit_devices
                SET last_seen_at=?
                WHERE id=? AND token_hash=? AND status='ACTIVE'
            """, (now, device_id, token_hash))
            if updated.rowcount != 1:
                return json_error("Device credential changed during heartbeat; retry.", 409)
        response = jsonify({
            "device_id": device["id"],
            "unit_id": device["unit_id"],
            "server_time": now,
            "last_sequence": device["last_sequence"],
            "unit_availability": device["availability"],
            "sync_endpoint": f"/api/network/devices/{device_id}/locations/batch",
            "max_batch_size": 100,
        })
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        return response

    @bp.get("/api/network/devices/<int(min=1,max=9223372036854775807):device_id>/dispatches")
    @network_limit("60 per minute", methods=("GET",), key_func=device_rate_limit_key)
    def device_dispatch_notifications(device_id):
        """Return confirmed assignments for this unit; this endpoint never accepts dispatch."""
        authorization = request.headers.get("Authorization", "")
        scheme, _, supplied_token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not supplied_token or len(supplied_token) > 200:
            return json_error("A valid device bearer token is required.", 401)
        raw_after = request.args.get("after_id", "0")
        raw_offer_after = request.args.get("after_offer_id", "0")
        raw_status_after = request.args.get("after_status_id")
        required_cursors = (raw_after, raw_offer_after)
        if any(not value.isascii() or not value.isdecimal() or len(value) > 19
               for value in required_cursors):
            return json_error("Dispatch and offer cursors must be non-negative 64-bit decimal integers.")
        if raw_status_after is not None and (
                not raw_status_after.isascii() or not raw_status_after.isdecimal()
                or len(raw_status_after) > 19):
            return json_error("Status cursor must be a non-negative 64-bit decimal integer.")
        after_id, after_offer_id = map(int, required_cursors)
        after_status_id = int(raw_status_after) if raw_status_after is not None else None
        if (after_id > 9223372036854775807 or after_offer_id > 9223372036854775807
                or (after_status_id is not None and after_status_id > 9223372036854775807)):
            return json_error("Dispatch, offer or status cursor exceeds the supported 64-bit range.")
        token_hash = hashlib.sha256(supplied_token.encode("utf-8")).hexdigest()
        with connect() as db:
            if not lock_device_scope(db, device_id, token_hash):
                return json_error("Device credential is invalid or revoked.", 401)
            device = db.execute("""
                SELECT d.id, d.unit_id, u.organization_id, d.status,
                       o.status AS organization_status
                FROM organization_unit_devices d
                JOIN organization_units u ON u.id=d.unit_id
                JOIN organizations o ON o.id=u.organization_id
                WHERE d.id=? AND d.token_hash=?
            """, (device_id, token_hash)).fetchone()
            if not device or device["status"] != "ACTIVE":
                return json_error("Device credential is invalid or revoked.", 401)
            if device["organization_status"] != "ACTIVE":
                return json_error("Dispatch notifications are disabled while the organization is not active.", 403)
            rows = db.execute("""
                SELECT dr.id AS dispatch_id, dr.incident_id, dr.confirmed_at,
                       dr.confirmation_note, dr.message AS dispatch_message,
                       i.title, i.description, i.category, i.severity,
                       i.priority, i.location, i.latitude, i.longitude,
                       i.status AS incident_status, i.created_at
                FROM dispatch_requests dr
                JOIN incidents i ON i.id=dr.incident_id
                WHERE dr.unit_id=? AND dr.status='CONFIRMED'
                  AND dr.id>?
                  AND LOWER(TRIM(COALESCE(i.status, ''))) NOT IN ('resolved', 'closed', 'cancelled')
                ORDER BY dr.id ASC LIMIT 21
            """, (device["unit_id"], after_id)).fetchall()
            offer_rows = db.execute("""
                SELECT dr.id AS offer_id, dr.incident_id, dr.created_at AS offered_at,
                       dr.message AS dispatch_message, i.title, i.description,
                       i.category, i.severity, i.priority, i.location,
                       i.latitude, i.longitude, i.status AS incident_status
                FROM dispatch_requests dr
                JOIN incidents i ON i.id=dr.incident_id
                WHERE dr.organization_id=? AND dr.status='PENDING'
                  AND dr.id>? AND LOWER(TRIM(COALESCE(i.status, ''))) NOT IN ('resolved', 'closed', 'cancelled')
                ORDER BY dr.id ASC LIMIT 21
            """, (device["organization_id"], after_offer_id)).fetchall()
            status_cursor_clause = " AND dr.id<?" if after_status_id is not None else ""
            status_cursor_params = (
                (device["organization_id"], after_status_id)
                if after_status_id is not None else (device["organization_id"],)
            )
            offer_status_rows = db.execute(f"""
                SELECT dr.id AS offer_id, dr.incident_id, dr.status,
                       dr.responded_at, dr.response_note, dr.confirmed_at,
                       dr.unit_id, i.status AS incident_status
                FROM dispatch_requests dr
                JOIN incidents i ON i.id=dr.incident_id
                WHERE dr.organization_id=?{status_cursor_clause}
                ORDER BY dr.id DESC LIMIT 101
            """, status_cursor_params).fetchall()
        has_more = len(rows) > 20
        selected = rows[:20]
        next_after = selected[-1]["dispatch_id"] if selected else after_id
        has_more_offers = len(offer_rows) > 20
        selected_offers = offer_rows[:20]
        next_offer_after = selected_offers[-1]["offer_id"] if selected_offers else after_offer_id
        has_more_offer_statuses = len(offer_status_rows) > 100
        selected_offer_statuses = offer_status_rows[:100]
        next_status_after = (
            selected_offer_statuses[-1]["offer_id"]
            if selected_offer_statuses else (after_status_id or 0)
        )
        response = jsonify({
            "device_id": device_id,
            "unit_id": device["unit_id"],
            "dispatches": [dict(row) for row in selected],
            "next_after_id": next_after,
            "has_more": has_more,
            "pending_offers": [dict(row) for row in selected_offers],
            "next_offer_after_id": next_offer_after,
            "has_more_offers": has_more_offers,
            "offer_statuses": [dict(row) for row in selected_offer_statuses],
            "next_status_after_id": next_status_after,
            "has_more_offer_statuses": has_more_offer_statuses,
            "dispatch_acceptance_required": "human_dispatcher_confirmation_already_recorded",
            "offer_decision_required": "authorized_human_organization_membership",
        })
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"
        return response

    device_location_view = bp.post(
        "/api/network/devices/<int(min=1,max=9223372036854775807):device_id>/location"
    )(network_limit("180 per minute")(device_location_update))
    device_heartbeat_view = device_heartbeat
    if csrf is not None:
        csrf.exempt(device_location_view)
        csrf.exempt(device_location_batch)
        csrf.exempt(device_heartbeat_view)

    @bp.post("/api/network/units/<int(min=1,max=9223372036854775807):unit_id>/availability")
    @login_required
    @network_limit("30 per minute")
    def update_unit_availability(unit_id):
        data = payload()
        raw_availability = data.get("availability", "")
        if not isinstance(raw_availability, str):
            return json_error("Availability must be text.")
        availability = raw_availability.strip().upper()
        if availability not in {"AVAILABLE", "OFFLINE", "MAINTENANCE"}:
            return json_error("Availability must be AVAILABLE, OFFLINE or MAINTENANCE.")
        with connect() as db:
            begin_network_write(db)
            # Match dispatch confirmation's organization-before-unit lock order.
            # Taking both joined locks in one query can deadlock against a
            # confirmation transaction that already holds the organization row.
            postgres = app.config.get("RESCUEIQ_USE_POSTGRES")
            owner = db.execute(
                "SELECT organization_id FROM organization_units WHERE id=?",
                (unit_id,),
            ).fetchone()
            if not owner:
                return json_error("Response unit not found.", 404)
            if postgres:
                db.execute(
                    "SELECT id FROM organizations WHERE id=? FOR UPDATE",
                    (owner["organization_id"],),
                ).fetchone()
            unit_lock = " FOR UPDATE" if postgres else ""
            unit = db.execute(f"""
                SELECT id, organization_id, availability, latitude, longitude, last_seen_at
                FROM organization_units WHERE id=?{unit_lock}
            """, (unit_id,)).fetchone()
            if not unit:
                return json_error("Response unit not found.", 404)
            member = lock_organization_member(
                db, unit["organization_id"], {"OWNER", "ADMIN", "DISPATCHER", "DRIVER"}
            )
            if not member:
                return json_error("You cannot update this response unit.", 403)
            if member["member_role"] == "DRIVER" and availability == "MAINTENANCE":
                return json_error("Only an organization owner, admin or dispatcher can set maintenance status.", 403)
            if unit["availability"] == "BUSY":
                return json_error("A confirmed busy unit must be released through dispatch review.", 409)
            freshness_clause = ""
            update_params = [availability, unit_id, unit["organization_id"], unit["availability"]]
            if availability == "AVAILABLE":
                cutoff = utc_text(datetime.now(timezone.utc) - timedelta(minutes=2))
                if (unit["latitude"] is None or unit["longitude"] is None
                        or not unit["last_seen_at"] or unit["last_seen_at"] < cutoff):
                    return json_error("A fresh GPS location is required before marking a unit available.", 409)
                # Recheck freshness in the write itself. Otherwise a location can
                # age past the two-minute boundary between the read and UPDATE.
                freshness_clause = """
                    AND latitude IS NOT NULL AND longitude IS NOT NULL
                    AND last_seen_at IS NOT NULL AND last_seen_at>=?
                """
                update_params.append(cutoff)
            updated = db.execute(f"""
                UPDATE organization_units SET availability=?
                WHERE id=? AND organization_id=? AND availability=?
                  AND EXISTS (
                      SELECT 1 FROM organizations o
                      WHERE o.id=organization_units.organization_id AND o.status='ACTIVE'
                  ){freshness_clause}
            """, tuple(update_params))
            if updated.rowcount != 1:
                return json_error("Unit availability changed concurrently. Refresh and try again.", 409)
            if record_audit_event and unit["availability"] != availability:
                record_audit_event(db, "organization.unit_availability_changed", "organization_unit", unit_id,
                                   {"organization_id": unit["organization_id"],
                                    "before": unit["availability"], "after": availability})
        return jsonify({"unit_id": unit_id, "availability": availability})

    @bp.get("/api/network/units/live")
    @login_required
    @admin_required
    @network_limit("120 per minute", methods=("GET",))
    def live_units():
        page = page_window()
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        with connect() as db:
            rows = db.execute("""
                SELECT u.id, CAST(u.id AS TEXT) AS id_string,
                       u.unit_name, u.unit_type, u.latitude, u.longitude,
                       u.availability, u.last_seen_at, o.id AS organization_id,
                       CAST(o.id AS TEXT) AS organization_id_string,
                       o.name AS organization_name, o.district, o.province
                FROM organization_units u JOIN organizations o ON o.id=u.organization_id
                WHERE o.status='ACTIVE' AND u.latitude IS NOT NULL AND u.longitude IS NOT NULL
                  AND u.last_seen_at >= ?
                ORDER BY o.province, o.district, u.unit_name, u.id LIMIT ? OFFSET ?
            """, (utc_text(datetime.now(timezone.utc) - timedelta(minutes=2)),
                  limit + 1, offset)).fetchall()
        return page_response("units", rows, limit, offset, {"freshness_seconds": 120})

    @bp.get("/api/network/admin/organizations/<int(min=1,max=9223372036854775807):organization_id>/units/available")
    @login_required
    @admin_required
    @network_limit("120 per minute", methods=("GET",))
    def admin_available_units(organization_id):
        page = page_window()
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        cutoff = utc_text(datetime.now(timezone.utc) - timedelta(minutes=2))
        with connect() as db:
            organization = db.execute(
                "SELECT id FROM organizations WHERE id=? AND status='ACTIVE'",
                (organization_id,),
            ).fetchone()
            if not organization:
                return json_error("Verified organization not found.", 404)
            rows = db.execute("""
                SELECT id, CAST(id AS TEXT) AS id_string,
                       unit_name, unit_type, availability, last_seen_at,
                       latitude, longitude
                FROM organization_units
                WHERE organization_id=? AND availability='AVAILABLE'
                  AND last_seen_at IS NOT NULL AND last_seen_at>=?
                ORDER BY unit_name, id LIMIT ? OFFSET ?
            """, (organization_id, cutoff, limit + 1, offset)).fetchall()
        return page_response("units", rows, limit, offset, {"freshness_seconds": 120})

    @bp.get("/api/network/routes/estimate")
    @login_required
    @admin_required
    @network_limit("60 per minute", methods=("GET",))
    def estimate_road_route():
        incident_id = request.args.get("incident_id", type=int)
        unit_id = request.args.get("unit_id", type=int)
        if (not incident_id or incident_id <= 0 or incident_id > 9223372036854775807
                or not unit_id or unit_id <= 0 or unit_id > 9223372036854775807):
            return json_error("Valid positive 64-bit incident_id and unit_id values are required.")
        api_key = os.environ.get("RESCUEIQ_GRAPHHOPPER_API_KEY", "").strip()
        if not api_key:
            return json_error("GraphHopper routing is not configured.", 503)
        profile = os.environ.get("RESCUEIQ_GRAPHHOPPER_PROFILE", "car").strip().lower()
        if profile not in {"car", "truck"}:
            return json_error("Configured GraphHopper vehicle profile is unsupported.", 503)
        cutoff = utc_text(datetime.now(timezone.utc) - timedelta(minutes=2))
        with connect() as db:
            route = db.execute("""
                SELECT i.id AS incident_id, i.status AS incident_status,
                       i.latitude AS incident_latitude, i.longitude AS incident_longitude,
                       u.id AS unit_id, u.latitude AS unit_latitude,
                       u.longitude AS unit_longitude, u.last_seen_at,
                       u.availability, o.status AS organization_status
                FROM incidents i
                JOIN organization_units u ON u.id=?
                JOIN organizations o ON o.id=u.organization_id
                WHERE i.id=?
            """, (unit_id, incident_id)).fetchone()
        if not route:
            return json_error("Incident or response unit not found.", 404)
        if route["organization_status"] != "ACTIVE":
            return json_error("The response unit's organization is not verified and active.", 409)
        if str(route["incident_status"]).casefold() in {"resolved", "closed", "cancelled"}:
            return json_error("Road routing is unavailable for a closed incident.", 409)
        if route["availability"] != "AVAILABLE" or not route["last_seen_at"] or route["last_seen_at"] < cutoff:
            return json_error("Road routing requires a fresh GPS location from an available unit.", 409)
        coords = (
            route["unit_latitude"], route["unit_longitude"],
            route["incident_latitude"], route["incident_longitude"],
        )
        if any(value is None or not math.isfinite(float(value)) for value in coords):
            return json_error("Incident and response unit must both have valid GPS coordinates.", 409)
        if not (-90 <= coords[0] <= 90 and -180 <= coords[1] <= 180
                and -90 <= coords[2] <= 90 and -180 <= coords[3] <= 180):
            return json_error("Stored GPS coordinates are outside valid geographic bounds.", 409)
        params = [
            ("point", f"{coords[0]},{coords[1]}"),
            ("point", f"{coords[2]},{coords[3]}"),
            ("profile", profile),
            ("calc_points", "false"),
            ("instructions", "false"),
            ("key", api_key),
        ]
        try:
            # The provider key is carried in the query string. Never follow a
            # provider redirect, and bound the response before JSON parsing.
            with requests.get(
                "https://graphhopper.com/api/1/route",
                params=params,
                headers={"Accept": "application/json", "Accept-Encoding": "identity"},
                timeout=(3, 8),
                allow_redirects=False,
                stream=True,
            ) as response:
                if not response.ok:
                    return json_error("GraphHopper could not calculate this route.", 502)
                content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if content_type != "application/json":
                    return json_error("GraphHopper returned an unexpected response format.", 502)
                raw = response.raw.read(1024 * 1024 + 1)
                if len(raw) > 1024 * 1024:
                    raise ValueError("GraphHopper response exceeded the size limit")
            provider_data = json.loads(raw)
            paths = provider_data.get("paths")
            if not isinstance(paths, list) or not paths:
                return json_error("GraphHopper returned no route for these coordinates.", 404)
            distance_meters = float(paths[0]["distance"])
            duration_seconds = float(paths[0]["time"]) / 1000.0
            if (not math.isfinite(distance_meters) or distance_meters <= 0
                    or not math.isfinite(duration_seconds) or duration_seconds <= 0):
                raise ValueError("Invalid GraphHopper route metrics")
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            # Do not log the request URL: GraphHopper requires the API key in it.
            return json_error("GraphHopper route calculation failed or returned invalid data.", 502)
        return jsonify({
            "incident_id": incident_id,
            "unit_id": unit_id,
            "provider": "GraphHopper",
            "profile": profile,
            "distance_meters": round(distance_meters, 1),
            "duration_seconds": round(duration_seconds),
            "traffic_aware": False,
            "limitations": "Road-network estimate only; current traffic, closures and emergency access are not verified.",
        })

    @bp.post("/api/network/incidents/<int(min=1,max=9223372036854775807):incident_id>/dispatch-offers")
    @login_required
    @admin_required
    @network_limit("30 per minute")
    def create_dispatch_offers(incident_id):
        data = payload()
        raw_ids = data.get("organization_ids")
        raw_message = data.get("message", "")
        if not isinstance(raw_message, str):
            return json_error("Dispatch message must be text.")
        message = raw_message.strip()
        if len(message) > 1000:
            return json_error("Dispatch message must not exceed 1000 characters.")
        if not isinstance(raw_ids, list) or not raw_ids or len(raw_ids) > 30:
            return json_error("Provide between 1 and 30 organization IDs.")
        organization_ids = []
        for value in raw_ids:
            if isinstance(value, bool) or not isinstance(value, (int, str)):
                return json_error("Organization IDs must be positive integers.")
            if isinstance(value, str) and (not value.isascii() or not value.isdecimal() or len(value) > 19):
                return json_error("Organization IDs must be positive 64-bit integers.")
            parsed = int(value)
            if parsed <= 0 or parsed > 9223372036854775807:
                return json_error("Organization IDs must be positive 64-bit integers.")
            if parsed not in organization_ids:
                organization_ids.append(parsed)
        stamp = utc_text()
        created = []
        created_events = []
        existing_offers = []
        skipped_organization_ids = []
        with connect() as db:
            begin_network_write(db)
            # Serialize offer creation against incident closure. Organization
            # rows are then locked in stable ID order so suspension cannot race
            # the active-organization check or deadlock two multi-org requests.
            incident_lock = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
            incident = db.execute(
                f"SELECT id, status FROM incidents WHERE id=?{incident_lock}",
                (incident_id,),
            ).fetchone()
            if not incident or str(incident["status"]).casefold() in {"resolved", "closed", "cancelled"}:
                return json_error("Active incident not found.", 404)
            org_lock = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
            active_organizations = set()
            for organization_id in sorted(organization_ids):
                org = db.execute(
                    f"SELECT id FROM organizations WHERE id=? AND status='ACTIVE'{org_lock}",
                    (organization_id,),
                ).fetchone()
                if org:
                    active_organizations.add(organization_id)
            skipped_organization_ids = [
                organization_id for organization_id in organization_ids
                if organization_id not in active_organizations
            ]
            for organization_id in organization_ids:
                if organization_id not in active_organizations:
                    continue
                row = db.execute("""
                    INSERT INTO dispatch_requests(
                        incident_id, organization_id, requested_by, status, message, created_at
                    ) VALUES (?, ?, ?, 'PENDING', ?, ?)
                    ON CONFLICT(incident_id, organization_id) DO NOTHING
                    RETURNING id
                """, (incident_id, organization_id, session["user_id"], message or None, stamp)).fetchone()
                if row:
                    created.append(row[0])
                    created_events.append((organization_id, row[0], "PENDING"))
                else:
                    existing = db.execute("""
                        SELECT id, status FROM dispatch_requests
                        WHERE incident_id=? AND organization_id=?
                    """, (incident_id, organization_id)).fetchone()
                    if existing:
                        existing_offers.append({
                            "organization_id": organization_id,
                            "request_id": existing["id"],
                            "status": existing["status"],
                        })
            if created and record_audit_event:
                record_audit_event(db, "dispatch.offers_created", "incident", incident_id,
                                   {"dispatch_request_ids": created})
        publish_dispatch_events(created_events)
        return jsonify({"incident_id": incident_id, "created_request_ids": created,
                        "created_count": len(created), "existing_offers": existing_offers,
                        "skipped_organization_ids": skipped_organization_ids}), 201 if created else 200

    @bp.post("/api/network/dispatch-requests/<int(min=1,max=9223372036854775807):request_id>/decision")
    @login_required
    @network_limit("60 per minute")
    def decide_dispatch_offer(request_id):
        data = payload()
        raw_decision = data.get("decision", "")
        raw_note = data.get("note", "")
        if not isinstance(raw_decision, str) or not isinstance(raw_note, str):
            return json_error("Decision and response note must be text.")
        decision = raw_decision.strip().upper()
        note = raw_note.strip()
        if len(note) > 1000:
            return json_error("Response note must not exceed 1000 characters.")
        if decision not in {"ACCEPT", "REJECT"}:
            return json_error("Decision must be ACCEPT or REJECT.")
        with connect() as db:
            begin_network_write(db)
            offer = db.execute("""
                SELECT d.id, d.organization_id, d.status, d.requested_by,
                       d.response_note, i.status AS incident_status
                FROM dispatch_requests d
                JOIN incidents i ON i.id=d.incident_id
                WHERE d.id=?
            """, (request_id,)).fetchone()
            if not offer:
                return json_error("Dispatch offer not found.", 404)
            # Serialize the response against organization suspension and
            # membership revocation, using the same organization-first lock
            # acquired by the membership administration workflows.
            if not lock_organization_member(
                db, offer["organization_id"], {"OWNER", "ADMIN", "DISPATCHER"}
            ):
                return json_error("You cannot respond to this organization's offer.", 403)
            dispatch_lock = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
            current_offer = db.execute(
                f"SELECT status, response_note FROM dispatch_requests WHERE id=?{dispatch_lock}",
                (request_id,),
            ).fetchone()
            if not current_offer:
                return json_error("Dispatch offer not found.", 404)
            if str(offer["incident_status"]).casefold() in {"resolved", "closed", "cancelled"}:
                return json_error("The incident is no longer active; this offer cannot be answered.", 409)
            status = "ACCEPTED" if decision == "ACCEPT" else "REJECTED"
            decision_message = (
                "Acceptance records organization availability; a human dispatcher must still confirm unit assignment."
                if status == "ACCEPTED" else "Dispatch offer rejected by the responding organization."
            )
            if current_offer["status"] == status:
                if (current_offer["response_note"] or "") == (note or ""):
                    return jsonify({"request_id": request_id, "status": status,
                                    "message": decision_message}), 200
                return json_error("This dispatch offer was already answered with a different note.", 409)
            if current_offer["status"] != "PENDING":
                return json_error("This dispatch offer has already been answered.", 409)
            updated = db.execute("""
                UPDATE dispatch_requests SET status=?, response_note=?, responded_at=?
                WHERE id=? AND status='PENDING'
                  AND EXISTS (
                      SELECT 1 FROM incidents i
                      WHERE i.id=dispatch_requests.incident_id
                        AND LOWER(TRIM(COALESCE(i.status, ''))) NOT IN ('resolved', 'closed', 'cancelled')
                  )
            """, (status, note or None, utc_text(), request_id))
            if updated.rowcount != 1:
                return json_error("Dispatch offer changed while you were responding. Refresh and try again.", 409)
            if record_audit_event:
                record_audit_event(db, "dispatch.offer_" + status.lower(), "dispatch_request",
                                   request_id, {"organization_id": offer["organization_id"], "note": note})
        publish_dispatch_event(offer["organization_id"], request_id, status)
        return jsonify({"request_id": request_id, "status": status,
                        "message": decision_message})

    @bp.post("/api/network/dispatch-requests/<int(min=1,max=9223372036854775807):request_id>/confirm")
    @login_required
    @admin_required
    @network_limit("30 per minute")
    def confirm_dispatch_offer(request_id):
        data = payload()
        raw_unit_id = data.get("unit_id")
        if isinstance(raw_unit_id, bool) or not (
                isinstance(raw_unit_id, int)
                or (isinstance(raw_unit_id, str) and raw_unit_id.isascii() and raw_unit_id.isdecimal() and len(raw_unit_id) <= 19)):
            return json_error("A valid positive 64-bit response unit ID is required.")
        unit_id = int(raw_unit_id)
        if unit_id <= 0 or unit_id > 9223372036854775807:
            return json_error("A valid positive 64-bit response unit ID is required.")
        raw_note = data.get("note", "")
        if not isinstance(raw_note, str):
            return json_error("Confirmation note must be text.")
        note = raw_note.strip()
        if len(note) > 1000:
            return json_error("Confirmation note must not exceed 1000 characters.")
        cutoff = utc_text(datetime.now(timezone.utc) - timedelta(minutes=2))
        try:
            with connect() as db:
                begin_network_write(db)
                postgres = app.config.get("RESCUEIQ_USE_POSTGRES")
                dispatch_ref = db.execute(
                    "SELECT incident_id, organization_id FROM dispatch_requests WHERE id=?",
                    (request_id,),
                ).fetchone()
                if not dispatch_ref:
                    return json_error("Dispatch offer not found.", 404)
                incident_lock = " FOR UPDATE" if postgres else ""
                incident = db.execute(
                    f"SELECT id, status FROM incidents WHERE id=?{incident_lock}",
                    (dispatch_ref["incident_id"],),
                ).fetchone()
                organization_lock = " FOR UPDATE" if postgres else ""
                organization = db.execute(
                    f"SELECT id, status FROM organizations WHERE id=?{organization_lock}",
                    (dispatch_ref["organization_id"],),
                ).fetchone()
                dispatch_lock = " FOR UPDATE" if postgres else ""
                offer = db.execute(
                    f"""SELECT id, incident_id, organization_id, status, unit_id, confirmation_note
                        FROM dispatch_requests
                        WHERE id=? AND incident_id=? AND organization_id=?{dispatch_lock}""",
                    (request_id, dispatch_ref["incident_id"], dispatch_ref["organization_id"]),
                ).fetchone()
                if not incident or not organization or not offer:
                    return json_error("Dispatch offer or its lifecycle records no longer exist.", 404)
                if organization["status"] != "ACTIVE":
                    return json_error("The responding organization is not active and verified.", 409)
                if str(incident["status"]).casefold() in {"resolved", "closed", "cancelled"}:
                    return json_error("The incident is no longer active.", 409)
                if offer["status"] == "CONFIRMED":
                    if offer["unit_id"] == unit_id and (offer["confirmation_note"] or "") == (note or ""):
                        return jsonify({"request_id": request_id, "unit_id": unit_id, "status": "CONFIRMED",
                                        "message": "Human dispatcher confirmation already exists. No external agency dispatch was sent."}), 200
                    return json_error("This dispatch offer already has a different confirmed assignment.", 409)
                if offer["status"] != "ACCEPTED":
                    return json_error("Only an accepted organization offer can be confirmed.", 409)
                claimed = db.execute("""
                    UPDATE organization_units SET availability='BUSY'
                    WHERE id=? AND organization_id=? AND availability='AVAILABLE'
                      AND latitude IS NOT NULL AND longitude IS NOT NULL
                      AND last_seen_at IS NOT NULL AND last_seen_at>=?
                """, (unit_id, offer["organization_id"], cutoff))
                if claimed.rowcount != 1:
                    return json_error("Choose a fresh, available unit from the responding organization.", 409)
                confirmed_at = utc_text()
                confirmed = db.execute("""
                    UPDATE dispatch_requests
                    SET status='CONFIRMED', unit_id=?, confirmed_by=?, confirmed_at=?, confirmation_note=?
                    WHERE id=? AND status='ACCEPTED'
                """, (unit_id, session["user_id"], confirmed_at, note or None, request_id))
                if confirmed.rowcount != 1:
                    raise DispatchConfirmationConflict()
                if record_audit_event:
                    record_audit_event(db, "dispatch.assignment_confirmed", "dispatch_request", request_id,
                                       {"organization_id": offer["organization_id"], "unit_id": unit_id,
                                        "confirmation_note": note})
        except DispatchConfirmationConflict:
            return json_error("Dispatch offer changed during confirmation. No unit assignment was saved.", 409)
        except Exception:
            app.logger.exception("Dispatch confirmation failed")
            return json_error("Dispatch confirmation could not be saved.", 500)
        publish_dispatch_event(offer["organization_id"], request_id, "CONFIRMED")
        return jsonify({"request_id": request_id, "unit_id": unit_id, "status": "CONFIRMED",
                        "message": "Human dispatcher confirmation recorded. No external agency dispatch was sent."})

    @bp.post("/api/network/dispatch-requests/<int(min=1,max=9223372036854775807):request_id>/reassign")
    @login_required
    @admin_required
    @network_limit("30 per minute")
    def reassign_dispatch_offer(request_id):
        data = payload()
        raw_unit_id = data.get("unit_id")
        if isinstance(raw_unit_id, bool) or not (
                isinstance(raw_unit_id, int)
                or (isinstance(raw_unit_id, str) and raw_unit_id.isascii()
                    and raw_unit_id.isdecimal() and len(raw_unit_id) <= 19)):
            return json_error("A valid positive 64-bit replacement unit ID is required.")
        unit_id = int(raw_unit_id)
        if unit_id <= 0 or unit_id > 9223372036854775807:
            return json_error("A valid positive 64-bit replacement unit ID is required.")
        raw_note = data.get("note", "")
        if not isinstance(raw_note, str):
            return json_error("Reassignment note must be text.")
        note = raw_note.strip()
        if len(note) > 1000:
            return json_error("Reassignment note must not exceed 1000 characters.")

        cutoff = utc_text(datetime.now(timezone.utc) - timedelta(minutes=2))
        try:
            with connect() as db:
                begin_network_write(db)
                # Lock in the global incident -> organization -> dispatch ->
                # unit order, matching incident resolution and offer creation.
                postgres = app.config.get("RESCUEIQ_USE_POSTGRES")
                dispatch_ref = db.execute(
                    "SELECT incident_id, organization_id FROM dispatch_requests WHERE id=?",
                    (request_id,),
                ).fetchone()
                if not dispatch_ref:
                    return json_error("Dispatch offer not found.", 404)
                incident_lock = " FOR UPDATE" if postgres else ""
                incident = db.execute(
                    f"SELECT id, status FROM incidents WHERE id=?{incident_lock}",
                    (dispatch_ref["incident_id"],),
                ).fetchone()
                organization_lock = " FOR UPDATE" if postgres else ""
                organization = db.execute(
                    f"SELECT id, status FROM organizations WHERE id=?{organization_lock}",
                    (dispatch_ref["organization_id"],),
                ).fetchone()
                dispatch_lock = " FOR UPDATE" if postgres else ""
                offer = db.execute(
                    f"""SELECT id, incident_id, organization_id, status, unit_id, confirmation_note
                        FROM dispatch_requests
                        WHERE id=? AND incident_id=? AND organization_id=?{dispatch_lock}""",
                    (request_id, dispatch_ref["incident_id"], dispatch_ref["organization_id"]),
                ).fetchone()
                if not incident or not organization or not offer:
                    return json_error("Dispatch offer or its lifecycle records no longer exist.", 404)
                if organization["status"] != "ACTIVE":
                    return json_error("The responding organization is not active and verified.", 409)
                if str(incident["status"]).casefold() in {"resolved", "closed", "cancelled"}:
                    return json_error("The incident is no longer active.", 409)
                if offer["status"] == "CONFIRMED" and offer["unit_id"] == unit_id:
                    if (offer["confirmation_note"] or "") == (note or ""):
                        return jsonify({"request_id": request_id, "unit_id": unit_id,
                                        "status": "CONFIRMED",
                                        "message": "This dispatch assignment already uses the selected unit."}), 200
                    return json_error("This unit is already assigned with a different confirmation note.", 409)
                if offer["status"] != "CONFIRMED" or offer["unit_id"] is None:
                    return json_error("Only a confirmed assignment can be reassigned.", 409)
                if unit_id == offer["unit_id"]:
                    return json_error("Choose a different replacement unit.", 409)

                unit_lock = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
                units = db.execute(f"""
                    SELECT id, organization_id, availability, latitude, longitude, last_seen_at
                    FROM organization_units
                    WHERE id IN (?, ?)
                    ORDER BY id{unit_lock}
                """, (offer["unit_id"], unit_id)).fetchall()
                units_by_id = {row["id"]: row for row in units}
                previous_unit = units_by_id.get(offer["unit_id"])
                replacement_unit = units_by_id.get(unit_id)
                if not previous_unit or previous_unit["organization_id"] != offer["organization_id"]:
                    return json_error("The existing assignment no longer belongs to the responding organization.", 409)
                if previous_unit["availability"] != "BUSY":
                    return json_error("The currently assigned unit is not marked BUSY; reconcile its status before reassignment.", 409)
                if not replacement_unit:
                    return json_error("Replacement response unit not found.", 404)
                if replacement_unit["organization_id"] != offer["organization_id"]:
                    return json_error("Replacement unit must belong to the responding organization.", 403)
                if (replacement_unit["availability"] != "AVAILABLE"
                        or replacement_unit["latitude"] is None
                        or replacement_unit["longitude"] is None
                        or not replacement_unit["last_seen_at"]
                        or replacement_unit["last_seen_at"] < cutoff):
                    return json_error("Choose a fresh, available unit from the responding organization.", 409)

                claimed = db.execute("""
                    UPDATE organization_units SET availability='BUSY'
                    WHERE id=? AND organization_id=? AND availability='AVAILABLE'
                      AND latitude IS NOT NULL AND longitude IS NOT NULL
                      AND last_seen_at IS NOT NULL AND last_seen_at>=?
                """, (unit_id, offer["organization_id"], cutoff))
                if claimed.rowcount != 1:
                    return json_error("Replacement unit changed during reassignment. Refresh and try again.", 409)

                reassigned_at = utc_text()
                updated = db.execute("""
                    UPDATE dispatch_requests
                    SET unit_id=?, confirmed_by=?, confirmed_at=?, confirmation_note=?
                    WHERE id=? AND status='CONFIRMED' AND unit_id=?
                """, (unit_id, session["user_id"], reassigned_at, note or None,
                      request_id, offer["unit_id"]))
                if updated.rowcount != 1:
                    raise DispatchConfirmationConflict()
                released = db.execute("""
                    UPDATE organization_units SET availability='OFFLINE'
                    WHERE id=? AND organization_id=? AND availability='BUSY'
                """, (offer["unit_id"], offer["organization_id"]))
                if released.rowcount != 1:
                    raise DispatchConfirmationConflict()
                if record_audit_event:
                    record_audit_event(
                        db, "dispatch.assignment_reassigned", "dispatch_request", request_id,
                        {"organization_id": offer["organization_id"],
                         "previous_unit_id": offer["unit_id"], "unit_id": unit_id,
                         "reassignment_note": note},
                    )
        except DispatchConfirmationConflict:
            return json_error("Dispatch assignment changed during reassignment; no replacement was saved.", 409)
        except Exception as exc:
            if is_integrity_conflict(exc):
                return json_error("Replacement unit is already assigned to another confirmed dispatch.", 409)
            app.logger.exception("Dispatch reassignment failed")
            return json_error("Dispatch reassignment could not be saved.", 500)
        publish_dispatch_event(offer["organization_id"], request_id, "CONFIRMED")
        return jsonify({"request_id": request_id, "previous_unit_id": offer["unit_id"],
                        "unit_id": unit_id, "status": "CONFIRMED",
                        "message": "Human dispatcher reassignment recorded. No external agency dispatch was sent."})

    @bp.post("/api/network/dispatch-requests/<int(min=1,max=9223372036854775807):request_id>/cancel")
    @login_required
    @admin_required
    @network_limit("30 per minute")
    def cancel_dispatch_offer(request_id):
        data = payload()
        raw_note = data.get("note", "")
        if not isinstance(raw_note, str):
            return json_error("Cancellation note must be text.")
        note = raw_note.strip()
        if len(note) > 1000:
            return json_error("Cancellation note must not exceed 1000 characters.")
        with connect() as db:
            begin_network_write(db)
            # Match confirmation/reassignment lock order: incident -> organization
            # -> dispatch -> unit. This avoids lock-order inversions under concurrent
            # cancellation, confirmation, reassignment and incident closure.
            postgres = app.config.get("RESCUEIQ_USE_POSTGRES")
            reference = db.execute("""
                SELECT incident_id, organization_id
                FROM dispatch_requests WHERE id=?
            """, (request_id,)).fetchone()
            if not reference:
                return json_error("Dispatch offer not found.", 404)
            incident_lock = " FOR UPDATE" if postgres else ""
            incident = db.execute(
                f"SELECT id, status FROM incidents WHERE id=?{incident_lock}",
                (reference["incident_id"],),
            ).fetchone()
            organization_lock = " FOR UPDATE" if postgres else ""
            organization = db.execute(
                f"SELECT id, status FROM organizations WHERE id=?{organization_lock}",
                (reference["organization_id"],),
            ).fetchone()
            dispatch_lock = " FOR UPDATE" if postgres else ""
            offer = db.execute(f"""
                SELECT id, organization_id, status, unit_id, confirmation_note
                FROM dispatch_requests
                WHERE id=? AND incident_id=? AND organization_id=?{dispatch_lock}
            """, (request_id, reference["incident_id"], reference["organization_id"])).fetchone()
            if not incident or not organization or not offer:
                return json_error("Dispatch offer lifecycle records no longer exist.", 404)
            if offer["status"] == "CANCELLED":
                if (offer["confirmation_note"] or "") == (note or ""):
                    return jsonify({"request_id": request_id, "status": "CANCELLED"}), 200
                return json_error("This dispatch offer was already cancelled with a different note.", 409)
            if offer["status"] not in {"PENDING", "ACCEPTED", "CONFIRMED"}:
                return json_error("This dispatch offer cannot be cancelled from its current status.", 409)
            cancelled = db.execute("""
                UPDATE dispatch_requests SET status='CANCELLED', confirmation_note=?
                WHERE id=? AND status=?
            """, (note or None, request_id, offer["status"]))
            if cancelled.rowcount != 1:
                return json_error("Dispatch offer changed during cancellation. Refresh and try again.", 409)
            if offer["unit_id"] is not None:
                # Cancellation does not assert that a unit is operationally
                # available. A member must explicitly set it available again.
                db.execute("""
                    UPDATE organization_units SET availability='OFFLINE'
                    WHERE id=? AND organization_id=? AND availability='BUSY'
                """, (offer["unit_id"], offer["organization_id"]))
            if record_audit_event:
                record_audit_event(db, "dispatch.offer_cancelled", "dispatch_request", request_id,
                                   {"organization_id": offer["organization_id"], "before": offer["status"],
                                    "note": note})
        publish_dispatch_event(offer["organization_id"], request_id, "CANCELLED")
        return jsonify({"request_id": request_id, "status": "CANCELLED"})

    @bp.post("/api/network/dispatch-requests/<int(min=1,max=9223372036854775807):request_id>/retry")
    @login_required
    @admin_required
    @network_limit("30 per minute")
    def retry_dispatch_offer(request_id):
        with connect() as db:
            begin_network_write(db)
            postgres = app.config.get("RESCUEIQ_USE_POSTGRES")
            reference = db.execute("""
                SELECT incident_id, organization_id FROM dispatch_requests WHERE id=?
            """, (request_id,)).fetchone()
            if not reference:
                return json_error("Dispatch offer not found.", 404)
            incident_lock = " FOR UPDATE" if postgres else ""
            incident = db.execute(
                f"SELECT id, status FROM incidents WHERE id=?{incident_lock}",
                (reference["incident_id"],),
            ).fetchone()
            organization_lock = " FOR UPDATE" if postgres else ""
            organization = db.execute(
                f"SELECT id, status FROM organizations WHERE id=?{organization_lock}",
                (reference["organization_id"],),
            ).fetchone()
            dispatch_lock = " FOR UPDATE" if postgres else ""
            offer = db.execute(f"""
                SELECT id, status, unit_id FROM dispatch_requests
                WHERE id=? AND incident_id=? AND organization_id=?{dispatch_lock}
            """, (request_id, reference["incident_id"], reference["organization_id"])).fetchone()
            if not incident or not organization or not offer:
                return json_error("Dispatch offer lifecycle records no longer exist.", 404)
            if str(incident["status"]).casefold() in {"resolved", "closed", "cancelled"}:
                return json_error("A closed incident cannot receive a new dispatch attempt.", 409)
            if organization["status"] != "ACTIVE":
                return json_error("Only an active verified organization can receive a dispatch offer.", 409)
            if offer["status"] == "PENDING":
                return jsonify({"request_id": request_id, "status": "PENDING",
                                "message": "The dispatch offer is already pending."}), 200
            if offer["status"] not in {"CANCELLED", "REJECTED"}:
                return json_error("Only a cancelled or rejected offer can be retried.", 409)
            if offer["unit_id"] is not None:
                # A terminal offer must not retain a live reservation. Refuse
                # recovery rather than silently freeing an inconsistent BUSY unit.
                return json_error("The previous unit assignment requires reconciliation before retry.", 409)
            retried = db.execute("""
                UPDATE dispatch_requests
                SET status='PENDING', response_note=NULL, responded_at=NULL,
                    unit_id=NULL, confirmed_by=NULL, confirmed_at=NULL, confirmation_note=NULL
                WHERE id=? AND status IN ('CANCELLED', 'REJECTED') AND unit_id IS NULL
            """, (request_id,))
            if retried.rowcount != 1:
                return json_error("Dispatch offer changed during retry. Refresh and try again.", 409)
            if record_audit_event:
                record_audit_event(
                    db, "dispatch.offer_retried", "dispatch_request", request_id,
                    {"incident_id": reference["incident_id"],
                     "organization_id": reference["organization_id"],
                     "previous_status": offer["status"]},
                )
        publish_dispatch_event(reference["organization_id"], request_id, "PENDING")
        return jsonify({"request_id": request_id, "status": "PENDING"}), 200

    @bp.get("/api/network/dispatch-requests")
    @login_required
    @network_limit("120 per minute", methods=("GET",))
    def organization_dispatch_requests():
        organization_id = request.args.get("organization_id", type=int)
        if (not organization_id or organization_id <= 0 or organization_id > 9223372036854775807
                or not organization_member(
                    organization_id, {"OWNER", "ADMIN", "DISPATCHER"}
                )):
            return json_error(
                "Active organization owner, administrator or dispatcher access is required.",
                403,
            )
        page = page_window(default_limit=200)
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        raw_search = request.args.get("q", "")
        if not isinstance(raw_search, str) or len(raw_search) > 200:
            return json_error("Dispatch inbox search must be 200 characters or fewer.")
        search = raw_search.strip().lower()
        status = str(request.args.get("status", "ALL")).strip().upper()
        if status not in {"ALL", "PENDING", "ACCEPTED", "REJECTED", "CONFIRMED", "CANCELLED"}:
            return json_error("Invalid dispatch inbox status.")
        limit, offset = page
        where = ["d.organization_id=?", "(?='ALL' OR d.status=?)"]
        params = [organization_id, status, status]
        if search:
            pattern = f"%{search}%"
            where.append("(LOWER(COALESCE(i.title, '')) LIKE ? OR LOWER(COALESCE(i.location, '')) LIKE ? OR LOWER(COALESCE(i.category, '')) LIKE ? OR LOWER(COALESCE(d.message, '')) LIKE ?)")
            params.extend((pattern, pattern, pattern, pattern))
        where_sql = " AND ".join(where)
        with connect() as db:
            rows = db.execute(f"""
                SELECT d.id, CAST(d.id AS TEXT) AS id_string,
                       d.incident_id, CAST(d.incident_id AS TEXT) AS incident_id_string,
                       d.status, d.message, d.response_note, d.created_at,
                       d.responded_at, d.unit_id, CAST(d.unit_id AS TEXT) AS unit_id_string,
                       d.confirmed_at, d.confirmation_note, i.title, i.category,
                       i.severity, i.location
                FROM dispatch_requests d JOIN incidents i ON i.id=d.incident_id
                WHERE {where_sql} ORDER BY d.id DESC LIMIT ? OFFSET ?
            """, (*params, limit + 1, offset)).fetchall()
            total_count = db.execute(f"""
                SELECT COUNT(*) AS total_count FROM dispatch_requests d
                JOIN incidents i ON i.id=d.incident_id WHERE {where_sql}
            """, tuple(params)).fetchone()["total_count"]
        return page_response("dispatch_requests", rows, limit, offset, {"total_count": int(total_count)})

    @bp.get("/api/network/admin/dispatch-requests")
    @login_required
    @admin_required
    @network_limit("120 per minute", methods=("GET",))
    def admin_dispatch_requests():
        status = str(request.args.get("status", "ALL")).strip().upper()
        if status not in {"PENDING", "ACCEPTED", "REJECTED", "CONFIRMED", "CANCELLED", "ALL"}:
            return json_error("Invalid dispatch request status.")
        raw_search = request.args.get("q", "")
        if not isinstance(raw_search, str) or len(raw_search) > 200:
            return json_error("Dispatch search must be 200 characters or fewer.")
        search = raw_search.strip().lower()
        page = page_window(default_limit=200)
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        where = ["(?='ALL' OR d.status=?)"]
        params = [status, status]
        if search:
            pattern = f"%{search}%"
            where.append("(LOWER(COALESCE(i.title, '')) LIKE ? OR LOWER(COALESCE(i.location, '')) LIKE ? OR LOWER(COALESCE(o.name, '')) LIKE ? OR LOWER(COALESCE(i.category, '')) LIKE ?)")
            params.extend((pattern, pattern, pattern, pattern))
        where_sql = " AND ".join(where)
        with connect() as db:
            rows = db.execute(f"""
                SELECT d.id, CAST(d.id AS TEXT) AS id_string,
                       d.incident_id, CAST(d.incident_id AS TEXT) AS incident_id_string,
                       d.organization_id, CAST(d.organization_id AS TEXT) AS organization_id_string,
                       d.status, d.message, d.response_note, d.unit_id,
                       CAST(d.unit_id AS TEXT) AS unit_id_string,
                       d.created_at, d.responded_at, d.confirmed_at, d.confirmation_note,
                       i.title AS incident_title, i.location AS incident_location,
                       o.name AS organization_name, u.unit_name
                FROM dispatch_requests d
                JOIN incidents i ON i.id=d.incident_id
                JOIN organizations o ON o.id=d.organization_id
                LEFT JOIN organization_units u ON u.id=d.unit_id
                WHERE {where_sql}
                ORDER BY d.id DESC LIMIT ? OFFSET ?
            """, (*params, limit + 1, offset)).fetchall()
            total_count = db.execute(f"""
                SELECT COUNT(*) AS total_count FROM dispatch_requests d
                JOIN incidents i ON i.id=d.incident_id
                JOIN organizations o ON o.id=d.organization_id
                WHERE {where_sql}
            """, tuple(params)).fetchone()["total_count"]
        return page_response("dispatch_requests", rows, limit, offset, {"total_count": int(total_count)})

    def conversation_access(db, conversation_id, lock_member=False):
        row = db.execute("""
            SELECT id, organization_id, incident_id, created_by FROM network_conversations WHERE id=?
        """, (conversation_id,)).fetchone()
        if not row:
            return None
        if session.get("role") == "admin":
            return row
        member = (
            lock_organization_member(db, row["organization_id"])
            if lock_member else organization_member(row["organization_id"], db=db)
        )
        return row if member else None

    @bp.get("/api/network/admin/conversations")
    @login_required
    @admin_required
    @network_limit("120 per minute", methods=("GET",))
    def admin_conversations():
        page = page_window(default_limit=100)
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        with connect() as db:
            rows = db.execute("""
                SELECT c.id, CAST(c.id AS TEXT) AS id_string,
                        c.incident_id, CAST(c.incident_id AS TEXT) AS incident_id_string,
                        c.organization_id, CAST(c.organization_id AS TEXT) AS organization_id_string,
                        c.created_by, c.created_at,
                       i.title AS incident_title, o.name AS organization_name,
                       (SELECT MAX(m.id) FROM network_messages m WHERE m.conversation_id=c.id) AS last_message_id,
                       (SELECT MAX(m.created_at) FROM network_messages m WHERE m.conversation_id=c.id) AS last_message_at,
                       (SELECT COUNT(*) FROM network_messages unread
                        WHERE unread.conversation_id=c.id
                          AND unread.sender_user_id<>?
                          AND unread.id > COALESCE((
                              SELECT r.last_read_message_id
                              FROM organization_conversation_reads r
                              WHERE r.conversation_id=c.id AND r.user_id=?
                          ), 0)) AS unread_count
                FROM network_conversations c
                JOIN incidents i ON i.id=c.incident_id
                JOIN organizations o ON o.id=c.organization_id
                ORDER BY COALESCE(last_message_id, 0) DESC, c.id DESC LIMIT ? OFFSET ?
            """, (session["user_id"], session["user_id"], limit + 1, offset)).fetchall()
        return page_response("conversations", rows, limit, offset)

    @bp.get("/api/network/my/conversations")
    @login_required
    @network_limit("120 per minute", methods=("GET",))
    def my_conversations():
        """List conversations visible to the signed-in user's active organizations."""
        page = page_window(default_limit=100)
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        with connect() as db:
            rows = db.execute("""
                SELECT c.id, CAST(c.id AS TEXT) AS id_string,
                       c.incident_id, CAST(c.incident_id AS TEXT) AS incident_id_string,
                       c.organization_id, CAST(c.organization_id AS TEXT) AS organization_id_string,
                       c.created_by, c.created_at,
                       i.title AS incident_title, o.name AS organization_name,
                       (SELECT MAX(m.id) FROM network_messages m
                        WHERE m.conversation_id=c.id) AS last_message_id,
                       (SELECT MAX(m.created_at) FROM network_messages m
                        WHERE m.conversation_id=c.id) AS last_message_at,
                       (SELECT COUNT(*) FROM network_messages unread
                        WHERE unread.conversation_id=c.id
                          AND unread.sender_user_id<>?
                          AND unread.id > COALESCE((
                              SELECT r.last_read_message_id
                              FROM organization_conversation_reads r
                              WHERE r.conversation_id=c.id AND r.user_id=?
                          ), 0)) AS unread_count
                FROM network_conversations c
                JOIN incidents i ON i.id=c.incident_id
                JOIN organizations o ON o.id=c.organization_id
                JOIN organization_members membership
                  ON membership.organization_id=c.organization_id
                 AND membership.user_id=? AND membership.status='ACTIVE'
                WHERE o.status='ACTIVE'
                ORDER BY COALESCE(last_message_id, 0) DESC, c.id DESC
                LIMIT ? OFFSET ?
            """, (session["user_id"], session["user_id"], session["user_id"],
                  limit + 1, offset)).fetchall()
        return page_response("conversations", rows, limit, offset)

    @bp.get("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/conversations")
    @login_required
    @member_required()
    @network_limit("120 per minute", methods=("GET",))
    def organization_conversations(organization_id):
        page = page_window(default_limit=100)
        if page is None:
            return json_error("limit must be 1–500 and offset must be between 0 and 1000000.")
        limit, offset = page
        with connect() as db:
            rows = db.execute("""
                SELECT c.id, CAST(c.id AS TEXT) AS id_string,
                        c.incident_id, CAST(c.incident_id AS TEXT) AS incident_id_string,
                        c.organization_id, CAST(c.organization_id AS TEXT) AS organization_id_string,
                        c.created_by, c.created_at,
                       i.title AS incident_title,
                       (SELECT MAX(m.id) FROM network_messages m WHERE m.conversation_id=c.id) AS last_message_id,
                       (SELECT MAX(m.created_at) FROM network_messages m WHERE m.conversation_id=c.id) AS last_message_at,
                       (SELECT COUNT(*) FROM network_messages unread
                        WHERE unread.conversation_id=c.id
                          AND unread.id > COALESCE((
                              SELECT r.last_read_message_id
                              FROM organization_conversation_reads r
                              WHERE r.conversation_id=c.id AND r.user_id=?
                          ), 0)) AS unread_count
                FROM network_conversations c JOIN incidents i ON i.id=c.incident_id
                WHERE c.organization_id=?
                ORDER BY COALESCE(last_message_id, 0) DESC, c.id DESC LIMIT ? OFFSET ?
            """, (session["user_id"], organization_id, limit + 1, offset)).fetchall()
        return page_response("conversations", rows, limit, offset)

    @bp.post("/api/network/incidents/<int(min=1,max=9223372036854775807):incident_id>/conversations")
    @login_required
    @admin_required
    @network_limit("30 per minute")
    def create_conversation(incident_id):
        data = payload()
        raw_organization_id = data.get("organization_id")
        if isinstance(raw_organization_id, bool) or not (
                isinstance(raw_organization_id, int)
                or (isinstance(raw_organization_id, str) and raw_organization_id.isascii()
                    and raw_organization_id.isdecimal() and len(raw_organization_id) <= 19)):
            return json_error("A valid positive 64-bit organization ID is required.")
        organization_id = int(raw_organization_id)
        if organization_id <= 0 or organization_id > 9223372036854775807:
            return json_error("A valid positive 64-bit organization ID is required.")
        with connect() as db:
            begin_network_write(db)
            # Lock both lifecycle records before creating the conversation so
            # incident closure or organization suspension cannot pass between
            # validation and insertion on PostgreSQL.
            lock_clause = " FOR UPDATE" if app.config.get("RESCUEIQ_USE_POSTGRES") else ""
            incident = db.execute(
                f"SELECT id, status FROM incidents WHERE id=?{lock_clause}", (incident_id,)
            ).fetchone()
            organization = db.execute(
                f"SELECT id FROM organizations WHERE id=? AND status='ACTIVE'{lock_clause}",
                (organization_id,),
            ).fetchone()
            if (not incident or str(incident["status"]).casefold() in {"resolved", "closed", "cancelled"}
                    or not organization):
                return json_error("Active incident and verified organization are required.", 404)
            row = db.execute("""
                INSERT INTO network_conversations(incident_id, organization_id, created_by, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(incident_id, organization_id) DO NOTHING
                RETURNING id
            """, (incident_id, organization_id, session["user_id"], utc_text())).fetchone()
            if row:
                conversation_id = row[0]
            else:
                existing = db.execute("""
                    SELECT id FROM network_conversations WHERE incident_id=? AND organization_id=?
                """, (incident_id, organization_id)).fetchone()
                conversation_id = existing[0]
            if row and record_audit_event:
                record_audit_event(db, "network.conversation_created", "network_conversation", conversation_id,
                                   {"incident_id": incident_id, "organization_id": organization_id})
        return jsonify({"conversation_id": conversation_id, "incident_id": incident_id,
                        "organization_id": organization_id}), 201 if row else 200

    @bp.post("/api/network/realtime-ticket")
    @login_required
    @network_limit("30 per minute")
    def create_realtime_ticket():
        """Mint a short-lived, conversation-scoped ticket for the separate WS gateway."""
        secret = os.environ.get("RESCUEIQ_REALTIME_TICKET_SECRET", "")
        if len(secret) < 32:
            return json_error("Real-time gateway ticket signing is not configured.", 503)
        data = payload()
        conversation_ids = data.get("conversation_ids")
        if not isinstance(conversation_ids, list) or not 1 <= len(conversation_ids) <= 10:
            return json_error("conversation_ids must contain between 1 and 10 conversation IDs.")
        normalized = []
        for raw_id in conversation_ids:
            if isinstance(raw_id, bool) or not (
                    isinstance(raw_id, int)
                    or (isinstance(raw_id, str) and raw_id.isascii()
                        and raw_id.isdecimal() and len(raw_id) <= 19)):
                return json_error("Conversation IDs must be positive integers.")
            conversation_id = int(raw_id)
            if conversation_id <= 0 or conversation_id > 9223372036854775807 or conversation_id in normalized:
                return json_error("Conversation IDs must be unique positive 64-bit integers.")
            normalized.append(conversation_id)
        with connect() as db:
            if not all(conversation_access(db, conversation_id) for conversation_id in normalized):
                return json_error("One or more conversations are not accessible.", 403)
        expires_at = int(datetime.now(timezone.utc).timestamp()) + 60
        claims = {"sub": int(session["user_id"]), "conversations": normalized, "exp": expires_at, "jti": secrets.token_urlsafe(24)}
        payload_bytes = json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
        encoded = base64.urlsafe_b64encode(payload_bytes).rstrip(b"=").decode("ascii")
        signature = hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()
        ticket = encoded + "." + base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
        response = jsonify({"ticket": ticket, "expires_at": expires_at, "expires_in": 60})
        response.headers["Cache-Control"] = "no-store, private"
        return response

    @bp.get("/api/network/conversations/<int(min=1,max=9223372036854775807):conversation_id>/events")
    @login_required
    @network_limit("30 per minute", methods=("GET",))
    def conversation_events(conversation_id):
        # Redis Pub/Sub carries notifications only; REST remains authoritative.
        # A missing shared Redis URL disables SSE rather than silently falling
        # back to process-local delivery that would fail across workers.
        redis_url = (
            os.environ.get("RESCUEIQ_REALTIME_REDIS_URL", "").strip()
            or os.environ.get("RESCUEIQ_RATE_LIMIT_STORAGE_URI", "").strip()
        )
        if not redis_url.startswith(("redis://", "rediss://")):
            return json_error("Real-time message delivery is not configured; use message refresh.", 503)
        with connect() as db:
            if not conversation_access(db, conversation_id):
                return json_error("You do not have access to this incident conversation.", 403)
        @stream_with_context
        def event_stream():
            client = None
            pubsub = None
            try:
                import redis
                client = redis.Redis.from_url(
                    redis_url, socket_connect_timeout=3, socket_timeout=20,
                    decode_responses=True,
                )
                pubsub = client.pubsub(ignore_subscribe_messages=True)
                pubsub.subscribe(f"rescueiq:network:conversation:{conversation_id}")
                yield "event: ready\ndata: {}\n\n"
                next_access_check = time.monotonic() + 15
                while True:
                    message = pubsub.get_message(timeout=1)
                    if message and message.get("type") == "message":
                        # Publish only bounded, validated identifiers. Never relay
                        # untrusted Redis payloads or message bodies to browsers.
                        event_data = _parse_conversation_notification(
                            message.get("data", ""), conversation_id
                        )
                        if event_data is not None:
                            yield "event: message\ndata: " + json.dumps(event_data, separators=(",", ":")) + "\n\n"
                    if time.monotonic() >= next_access_check:
                        # Authorization is time-based, not traffic-based: a busy
                        # conversation must not keep a removed member's stream alive.
                        with connect() as db:
                            if not conversation_access(db, conversation_id):
                                yield "event: access_revoked\ndata: {}\n\n"
                                break
                        next_access_check = time.monotonic() + 15
                        yield ": keep-alive\n\n"
            except GeneratorExit:
                raise
            except Exception:
                app.logger.exception("Network conversation event stream stopped")
                yield "event: unavailable\ndata: {}\n\n"
            finally:
                try:
                    if pubsub is not None:
                        pubsub.close()
                except Exception:
                    app.logger.warning("Network conversation Pub/Sub cleanup failed")
                finally:
                    if client is not None:
                        client.close()

        response = Response(event_stream(), mimetype="text/event-stream")
        response.headers["Cache-Control"] = "no-cache, no-store, private"
        response.headers["X-Accel-Buffering"] = "no"
        response.headers["Connection"] = "keep-alive"
        return response

    @bp.get("/api/network/organizations/<int(min=1,max=9223372036854775807):organization_id>/dispatch-events")
    @login_required
    @network_limit("30 per minute", methods=("GET",))
    def organization_dispatch_events(organization_id):
        redis_url = (
            os.environ.get("RESCUEIQ_REALTIME_REDIS_URL", "").strip()
            or os.environ.get("RESCUEIQ_RATE_LIMIT_STORAGE_URI", "").strip()
        )
        if not redis_url.startswith(("redis://", "rediss://")):
            return json_error("Dispatch live updates are unavailable; refresh the dispatch list.", 503)
        with connect() as db:
            if session.get("role") != "admin" and not organization_member(organization_id, db=db):
                return json_error("Active organization membership is required.", 403)

        @stream_with_context
        def event_stream():
            client = None
            pubsub = None
            try:
                import redis
                client = redis.Redis.from_url(
                    redis_url, socket_connect_timeout=3, socket_timeout=20,
                    decode_responses=True,
                )
                pubsub = client.pubsub(ignore_subscribe_messages=True)
                pubsub.subscribe(f"rescueiq:network:organization:{organization_id}:dispatch")
                yield "event: ready\ndata: {}\n\n"
                next_access_check = time.monotonic() + 15
                while True:
                    message = pubsub.get_message(timeout=1)
                    if message and message.get("type") == "message":
                        raw = message.get("data", "")
                        if not isinstance(raw, str) or len(raw.encode("utf-8")) > 4096:
                            continue
                        try:
                            payload_data = json.loads(raw)
                        except (TypeError, json.JSONDecodeError):
                            continue
                        if (not isinstance(payload_data, dict)
                                or set(payload_data) != {"event_id", "organization_id", "dispatch_id", "status", "updated_at"}
                                or payload_data.get("organization_id") != organization_id
                                or isinstance(payload_data.get("organization_id"), bool)
                                or not isinstance(payload_data.get("dispatch_id"), int)
                                or isinstance(payload_data.get("dispatch_id"), bool)
                                or not 0 < payload_data["dispatch_id"] <= 9223372036854775807
                                or not isinstance(payload_data.get("status"), str)
                                or payload_data["status"] not in {"PENDING", "ACCEPTED", "REJECTED", "CONFIRMED", "CANCELLED"}
                                or not isinstance(payload_data.get("event_id"), str)
                                or len(payload_data["event_id"]) != 32
                                or any(char not in "0123456789abcdef" for char in payload_data["event_id"])
                                or not isinstance(payload_data.get("updated_at"), str)
                                or len(payload_data["updated_at"]) > 64):
                            continue
                        yield "event: dispatch\ndata: " + json.dumps(payload_data, separators=(",", ":")) + "\n\n"
                    if time.monotonic() >= next_access_check:
                        with connect() as db:
                            if session.get("role") != "admin" and not organization_member(organization_id, db=db):
                                yield "event: access_revoked\ndata: {}\n\n"
                                break
                        next_access_check = time.monotonic() + 15
                        yield ": keep-alive\n\n"
            except GeneratorExit:
                raise
            except Exception:
                app.logger.warning("Organization dispatch event stream stopped")
                yield "event: unavailable\ndata: {}\n\n"
            finally:
                try:
                    if pubsub is not None:
                        pubsub.close()
                except Exception:
                    app.logger.warning("Dispatch Pub/Sub cleanup failed")
                finally:
                    if client is not None:
                        client.close()

        response = Response(event_stream(), mimetype="text/event-stream")
        response.headers["Cache-Control"] = "no-cache, no-store, private"
        response.headers["X-Accel-Buffering"] = "no"
        response.headers["Connection"] = "keep-alive"
        return response

    @bp.route("/api/network/conversations/<int(min=1,max=9223372036854775807):conversation_id>/messages", methods=["GET", "POST"])
    @login_required
    @network_limit("120 per minute", methods=("GET",))
    @network_limit("60 per minute", methods=("POST",))
    def conversation_messages(conversation_id):
        if request.method == "POST":
            raw_idempotency_key = request.headers.get("Idempotency-Key", "").strip()
            idempotency_key = None
            if raw_idempotency_key:
                try:
                    parsed_key = uuid.UUID(raw_idempotency_key)
                except (ValueError, AttributeError):
                    return json_error("Idempotency-Key must be a canonical UUID.")
                if str(parsed_key) != raw_idempotency_key.lower():
                    return json_error("Idempotency-Key must be a canonical UUID.")
                idempotency_key = str(parsed_key)
            with connect() as db:
                begin_network_write(db)
                if not conversation_access(db, conversation_id, lock_member=True):
                    return json_error("You do not have access to this incident conversation.", 403)
                data = payload()
                raw_message = data.get("message", "")
                if not isinstance(raw_message, str):
                    return json_error("Message must be text.")
                message = raw_message.strip()
                if not message or len(message) > 4000:
                    return json_error("Message must contain 1–4000 characters.")
                if idempotency_key:
                    row = db.execute("""
                        INSERT INTO network_messages(
                            conversation_id, sender_user_id, message_text, created_at, client_request_id
                        ) VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT DO NOTHING
                        RETURNING id
                    """, (conversation_id, session["user_id"], message, utc_text(),
                          idempotency_key)).fetchone()
                    created = row is not None
                    if row:
                        message_id = row[0]
                    else:
                        existing = db.execute("""
                            SELECT id, message_text FROM network_messages
                            WHERE conversation_id=? AND sender_user_id=? AND client_request_id=?
                        """, (conversation_id, session["user_id"], idempotency_key)).fetchone()
                        if not existing or existing["message_text"] != message:
                            return json_error("Idempotency-Key was already used for a different message.", 409)
                        message_id = existing["id"]
                else:
                    row = db.execute("""
                        INSERT INTO network_messages(
                            conversation_id, sender_user_id, message_text, created_at
                        ) VALUES (?, ?, ?, ?) RETURNING id
                    """, (conversation_id, session["user_id"], message, utc_text())).fetchone()
                    message_id = row[0]
                    created = True
                if created and record_audit_event:
                    record_audit_event(db, "network.message_sent", "network_conversation", conversation_id,
                                       {"message_id": message_id, "sender_user_id": session["user_id"]})
            redis_url = (
                os.environ.get("RESCUEIQ_REALTIME_REDIS_URL", "").strip()
                or os.environ.get("RESCUEIQ_RATE_LIMIT_STORAGE_URI", "").strip()
            )
            if created and redis_url.startswith(("redis://", "rediss://")):
                try:
                    import redis
                    publisher = redis.Redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
                    try:
                        publisher.publish(
                            f"rescueiq:network:conversation:{conversation_id}",
                            json.dumps({"conversation_id": conversation_id, "message_id": message_id}),
                        )
                    finally:
                        publisher.close()
                except Exception:
                    app.logger.exception("Network message saved but live notification publish failed")
            return jsonify({"message_id": message_id, "message_id_string": str(message_id),
                            "conversation_id": conversation_id}), 201 if created else 200

        with connect() as db:
            if not conversation_access(db, conversation_id):
                return json_error("You do not have access to this incident conversation.", 403)
            raw_search = request.args.get("search", "")
            if not isinstance(raw_search, str) or len(raw_search) > 200:
                return json_error("search must be 200 characters or fewer.")
            search_term = raw_search.strip()
            search_pattern = "%" + search_term.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
            raw_after_id = request.args.get("after_id")
            raw_before_id = request.args.get("before_id")
            if raw_after_id is not None and raw_before_id is not None:
                return json_error("Use either after_id or before_id, not both.")
            raw_cursor = raw_before_id if raw_before_id is not None else raw_after_id
            cursor_id = request.args.get("before_id" if raw_before_id is not None else "after_id", default=0, type=int)
            if (cursor_id < 0 or cursor_id > 9223372036854775807
                    or (raw_cursor is not None and str(cursor_id) != raw_cursor)):
                return json_error("Message cursor must be a non-negative 64-bit integer.")
            if raw_before_id is not None:
                rows = db.execute("""
                    SELECT m.id, CAST(m.id AS TEXT) AS id_string, m.sender_user_id, u.name AS sender_name,
                           m.message_text, m.created_at
                    FROM network_messages m JOIN users u ON u.id=m.sender_user_id
                    WHERE m.conversation_id=? AND m.id<?
                      AND (?='' OR LOWER(m.message_text) LIKE LOWER(?) ESCAPE '!')
                    ORDER BY m.id DESC LIMIT 101
                """, (conversation_id, cursor_id, search_term, search_pattern)).fetchall()
                has_more = len(rows) > 100
                rows = list(reversed(rows[:100]))
            elif raw_after_id is None:
                rows = db.execute("""
                    SELECT m.id, CAST(m.id AS TEXT) AS id_string, m.sender_user_id, u.name AS sender_name,
                           m.message_text, m.created_at
                    FROM network_messages m JOIN users u ON u.id=m.sender_user_id
                    WHERE m.conversation_id=?
                      AND (?='' OR LOWER(m.message_text) LIKE LOWER(?) ESCAPE '!')
                    ORDER BY m.id DESC LIMIT 101
                """, (conversation_id, search_term, search_pattern)).fetchall()
                has_more = len(rows) > 100
                rows = list(reversed(rows[:100]))
            else:
                rows = db.execute("""
                    SELECT m.id, CAST(m.id AS TEXT) AS id_string, m.sender_user_id, u.name AS sender_name,
                           m.message_text, m.created_at
                    FROM network_messages m JOIN users u ON u.id=m.sender_user_id
                    WHERE m.conversation_id=? AND m.id>?
                      AND (?='' OR LOWER(m.message_text) LIKE LOWER(?) ESCAPE '!')
                    ORDER BY m.id ASC LIMIT 101
                """, (conversation_id, cursor_id, search_term, search_pattern)).fetchall()
                has_more = len(rows) > 100
                rows = rows[:100]
        messages = [dict(row) for row in rows]
        next_after_id = messages[-1]["id"] if messages else cursor_id
        return jsonify({"messages": messages, "next_after_id": next_after_id,
                        "next_after_id_string": str(next_after_id),
                        "has_more": has_more})

    @bp.route("/api/network/conversations/<int(min=1,max=9223372036854775807):conversation_id>/read", methods=["GET", "POST"])
    @login_required
    @network_limit("120 per minute", methods=("GET",))
    @network_limit("60 per minute", methods=("POST",))
    def conversation_read_receipt(conversation_id):
        with connect() as db:
            if request.method == "POST":
                begin_network_write(db)
            if not conversation_access(
                db, conversation_id, lock_member=request.method == "POST"
            ):
                return json_error("You do not have access to this incident conversation.", 403)
            user_id = session["user_id"]
            if request.method == "POST":
                data = payload()
                raw_message_id = data.get("message_id")
                if isinstance(raw_message_id, bool) or not isinstance(raw_message_id, (int, str)):
                    return json_error("message_id must be a non-negative 64-bit integer.")
                if isinstance(raw_message_id, str) and (
                        not raw_message_id.isascii() or not raw_message_id.isdecimal()
                        or len(raw_message_id) > 19):
                    return json_error("message_id must be a non-negative 64-bit integer.")
                parsed_message_id = int(raw_message_id)
                if isinstance(raw_message_id, str) and str(parsed_message_id) != raw_message_id:
                    return json_error("message_id must be a canonical non-negative 64-bit integer.")
                raw_message_id = parsed_message_id
                if raw_message_id < 0 or raw_message_id > 9223372036854775807:
                    return json_error("message_id must be a non-negative 64-bit integer.")
                if raw_message_id:
                    exists = db.execute("""
                        SELECT 1 FROM network_messages
                        WHERE id=? AND conversation_id=?
                    """, (raw_message_id, conversation_id)).fetchone()
                    if not exists:
                        return json_error("Message does not belong to this conversation.", 400)
                advanced_receipt = db.execute("""
                    INSERT INTO organization_conversation_reads(
                        conversation_id, user_id, last_read_message_id, updated_at
                    ) VALUES (?, ?, ?, ?)
                    ON CONFLICT(conversation_id, user_id) DO UPDATE SET
                        last_read_message_id=excluded.last_read_message_id,
                        updated_at=excluded.updated_at
                    WHERE excluded.last_read_message_id >
                          organization_conversation_reads.last_read_message_id
                    RETURNING last_read_message_id, updated_at
                """, (conversation_id, user_id, raw_message_id, utc_text())).fetchone()
                receipt = advanced_receipt or db.execute("""
                    SELECT last_read_message_id, updated_at
                    FROM organization_conversation_reads
                    WHERE conversation_id=? AND user_id=?
                """, (conversation_id, user_id)).fetchone()
                if advanced_receipt and record_audit_event:
                    record_audit_event(db, "network.conversation_read", "network_conversation",
                                       conversation_id, {"last_read_message_id": receipt["last_read_message_id"]})
                return jsonify({"conversation_id": conversation_id,
                                "last_read_message_id": receipt["last_read_message_id"],
                                "last_read_message_id_string": str(receipt["last_read_message_id"]),
                                "updated_at": receipt["updated_at"]})
            receipt = db.execute("""
                SELECT last_read_message_id, updated_at
                FROM organization_conversation_reads
                WHERE conversation_id=? AND user_id=?
            """, (conversation_id, user_id)).fetchone()
        last_read_message_id = receipt["last_read_message_id"] if receipt else 0
        return jsonify({"conversation_id": conversation_id,
                        "last_read_message_id": last_read_message_id,
                        "last_read_message_id_string": str(last_read_message_id),
                        "updated_at": receipt["updated_at"] if receipt else None})


    @bp.get("/api/network/admin/overview")
    @login_required
    @admin_required
    @network_limit("60 per minute", methods=("GET",))
    def network_admin_overview():
        """Return live national-network KPIs for the administrator command dashboard."""
        with connect() as db:
            organizations = db.execute("""
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status='ACTIVE' THEN 1 ELSE 0 END) AS active,
                    SUM(CASE WHEN status='PENDING' THEN 1 ELSE 0 END) AS pending,
                    SUM(CASE WHEN status='SUSPENDED' THEN 1 ELSE 0 END) AS suspended
                FROM organizations
            """).fetchone()
            telemetry_cutoff = utc_text(datetime.now(timezone.utc) - timedelta(minutes=2))
            units = db.execute("""
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN u.availability='AVAILABLE' THEN 1 ELSE 0 END) AS available,
                    SUM(CASE WHEN u.availability='BUSY' THEN 1 ELSE 0 END) AS busy,
                    SUM(CASE WHEN u.availability='OFFLINE' THEN 1 ELSE 0 END) AS offline,
                    SUM(CASE WHEN u.availability='MAINTENANCE' THEN 1 ELSE 0 END) AS maintenance,
                    SUM(CASE WHEN u.last_seen_at IS NOT NULL AND u.last_seen_at>=? THEN 1 ELSE 0 END) AS fresh,
                    SUM(CASE WHEN u.last_seen_at IS NOT NULL AND u.last_seen_at<? THEN 1 ELSE 0 END) AS stale,
                    SUM(CASE WHEN u.latitude IS NULL OR u.longitude IS NULL THEN 1 ELSE 0 END) AS without_location
                FROM organization_units u
                JOIN organizations o ON o.id=u.organization_id
                WHERE o.status='ACTIVE'
            """, (telemetry_cutoff, telemetry_cutoff)).fetchone()
            dispatches = db.execute("""
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status='PENDING' THEN 1 ELSE 0 END) AS pending,
                    SUM(CASE WHEN status='ACCEPTED' THEN 1 ELSE 0 END) AS accepted,
                    SUM(CASE WHEN status='CONFIRMED' THEN 1 ELSE 0 END) AS confirmed,
                    SUM(CASE WHEN status='REJECTED' THEN 1 ELSE 0 END) AS rejected,
                    SUM(CASE WHEN status='CANCELLED' THEN 1 ELSE 0 END) AS cancelled
                FROM dispatch_requests
            """).fetchone()
            conversations = db.execute("""
                SELECT COUNT(*) AS total,
                       (SELECT COUNT(*) FROM network_messages
                        WHERE created_at >= ?) AS messages_24h
                FROM network_conversations
            """, (utc_text(datetime.now(timezone.utc) - timedelta(hours=24)),)).fetchone()
            incident_rows = db.execute("""
                SELECT status, COUNT(*) AS count
                FROM incidents
                GROUP BY status
                ORDER BY status
            """).fetchall()
        def count_value(row, key):
            value = row[key]
            return int(value or 0)
        return jsonify({
            "organizations": {
                "total": count_value(organizations, "total"),
                "active": count_value(organizations, "active"),
                "pending": count_value(organizations, "pending"),
                "suspended": count_value(organizations, "suspended"),
            },
            "units": {
                "total": count_value(units, "total"),
                "available": count_value(units, "available"),
                "busy": count_value(units, "busy"),
                "offline": count_value(units, "offline"),
                "maintenance": count_value(units, "maintenance"),
                "fresh_telemetry": count_value(units, "fresh"),
                "stale_telemetry": count_value(units, "stale"),
                "without_location": count_value(units, "without_location"),
                "telemetry_freshness_seconds": 120,
            },
            "dispatches": {
                "total": count_value(dispatches, "total"),
                "pending": count_value(dispatches, "pending"),
                "accepted": count_value(dispatches, "accepted"),
                "confirmed": count_value(dispatches, "confirmed"),
                "rejected": count_value(dispatches, "rejected"),
                "cancelled": count_value(dispatches, "cancelled"),
            },
            "coordination": {
                "conversations": count_value(conversations, "total"),
                "messages_24h": count_value(conversations, "messages_24h"),
            },
            "incidents_by_status": [
                {"status": row["status"], "count": int(row["count"] or 0)}
                for row in incident_rows
            ],
            "generated_at": utc_text(),
        })

    app.register_blueprint(bp)
    return bp