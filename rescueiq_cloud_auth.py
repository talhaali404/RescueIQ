"""Short-lived Vercel OIDC → Google Workload Identity Federation helper.

The Vercel OIDC token is read from the current Flask request header on every
invocation. The resulting Google ID token is cached briefly per deployment.
No long-lived Google key or service-account JSON is stored by RescueIQ.
"""
from __future__ import annotations

import os
import threading
import time
from urllib.parse import quote, urlsplit

import requests
from flask import has_request_context, request

_TOKEN_CACHE: dict[tuple[str, ...], tuple[str, float]] = {}
_TOKEN_CACHE_LOCK = threading.Lock()
_CACHE_SECONDS = 45 * 60
_MAX_RESPONSE_BYTES = 16384


class CloudIdentityUnavailable(RuntimeError):
    """Raised when Vercel OIDC cannot be exchanged for a Cloud Run ID token."""


def _json_response(response: requests.Response, service: str) -> dict:
    """Read token-exchange JSON with a hard memory bound and always close the response."""
    try:
        if response.status_code != 200:
            raise CloudIdentityUnavailable(f"{service} token exchange failed.")
        if not response.headers.get("Content-Type", "").lower().startswith("application/json"):
            raise CloudIdentityUnavailable(f"{service} returned an invalid content type.")
        body = bytearray()
        try:
            for chunk in response.iter_content(chunk_size=4096):
                if not chunk:
                    continue
                body.extend(chunk)
                if len(body) > _MAX_RESPONSE_BYTES:
                    raise CloudIdentityUnavailable(f"{service} response exceeded the allowed size.")
        except CloudIdentityUnavailable:
            raise
        except requests.RequestException as exc:
            raise CloudIdentityUnavailable(f"{service} response could not be read.") from exc
        try:
            data = requests.compat.json.loads(bytes(body))
        except (UnicodeDecodeError, ValueError, TypeError) as exc:
            raise CloudIdentityUnavailable(f"{service} returned invalid JSON.") from exc
        if not isinstance(data, dict):
            raise CloudIdentityUnavailable(f"{service} returned an invalid response.")
        return data
    finally:
        response.close()


def _vercel_subject_token(timeout: float, audience: str) -> str:
    if not has_request_context():
        raise CloudIdentityUnavailable("Vercel OIDC requires an active hosted request.")
    subject_token = request.headers.get("x-vercel-oidc-token", "").strip()
    if len(subject_token) < 100 or subject_token.count(".") != 2:
        raise CloudIdentityUnavailable("Vercel OIDC request token is missing or malformed.")
    try:
        response = requests.post(
            "https://oidc.vercel.com/~token",
            json={"token": subject_token, "aud": audience},
            headers={"Accept": "application/json"},
            timeout=(3, timeout),
            allow_redirects=False,
            stream=True,
        )
    except requests.RequestException as exc:
        raise CloudIdentityUnavailable("Vercel OIDC token exchange is unreachable.") from exc
    data = _json_response(response, "Vercel OIDC")
    token = data.get("token")
    if not isinstance(token, str) or len(token) < 100:
        raise CloudIdentityUnavailable("Vercel OIDC did not return a usable token.")
    return token


def _is_vercel_host(hostname: str) -> bool:
    """Reject the Vercel-owned hostname and all of its subdomains."""
    normalized = hostname.rstrip(".").lower()
    blocked_domain = "vercel.com"
    return normalized == blocked_domain or normalized.endswith("." + blocked_domain)


def _google_id_token(timeout: float, scanner_url: str) -> str:
    if not has_request_context() or not request.headers.get("x-vercel-oidc-token", "").strip():
        raise CloudIdentityUnavailable("Vercel OIDC request token is missing.")
    wif_audience = os.environ.get("RESCUEIQ_GOOGLE_WIF_AUDIENCE", "").strip()
    vercel_audience = os.environ.get("RESCUEIQ_VERCEL_OIDC_AUDIENCE", "").strip()
    service_account = os.environ.get("RESCUEIQ_GOOGLE_SERVICE_ACCOUNT_EMAIL", "").strip()
    id_token_audience = os.environ.get("RESCUEIQ_CLOUD_SCANNER_IAM_AUDIENCE", "").strip() or scanner_url
    if not wif_audience.startswith("//iam.googleapis.com/projects/"):
        raise CloudIdentityUnavailable("Google Workload Identity Provider audience is invalid.")
    parsed_vercel_audience = urlsplit(vercel_audience)
    if (
        parsed_vercel_audience.scheme != "https"
        or not parsed_vercel_audience.hostname
        or _is_vercel_host(parsed_vercel_audience.hostname)
        or parsed_vercel_audience.path not in {"", "/"}
        or parsed_vercel_audience.query
        or parsed_vercel_audience.fragment
        or parsed_vercel_audience.username
        or parsed_vercel_audience.password
    ):
        raise CloudIdentityUnavailable("Vercel OIDC custom audience is invalid.")
    if not service_account.endswith(".iam.gserviceaccount.com"):
        raise CloudIdentityUnavailable("Google scanner invoker service account is invalid.")
    parsed_audience = urlsplit(id_token_audience)
    if (
        parsed_audience.scheme != "https"
        or not parsed_audience.hostname
        or parsed_audience.path not in {"", "/"}
        or parsed_audience.query
        or parsed_audience.fragment
    ):
        raise CloudIdentityUnavailable("Cloud Run ID-token audience is invalid.")

    cache_key = (
        scanner_url,
        wif_audience,
        vercel_audience,
        service_account,
        id_token_audience,
        os.environ.get("VERCEL_PROJECT_ID", ""),
        os.environ.get("VERCEL_DEPLOYMENT_ID", ""),
        os.environ.get("VERCEL_ENV", ""),
    )
    subject_token = _vercel_subject_token(timeout, vercel_audience)
    try:
        sts_response = requests.post(
            "https://sts.googleapis.com/v1/token",
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
                "audience": wif_audience,
                "requested_token_type": "urn:ietf:params:oauth:token-type:access_token",
                "scope": "https://www.googleapis.com/auth/cloud-platform",
                "subject_token_type": "urn:ietf:params:oauth:token-type:jwt",
                "subject_token": subject_token,
            },
            headers={"Accept": "application/json"},
            timeout=(3, timeout),
            allow_redirects=False,
            stream=True,
        )
    except requests.RequestException as exc:
        raise CloudIdentityUnavailable("Google Security Token Service is unreachable.") from exc
    sts_data = _json_response(sts_response, "Google STS")
    access_token = sts_data.get("access_token")
    if not isinstance(access_token, str) or len(access_token) < 100:
        raise CloudIdentityUnavailable("Google STS did not return an access token.")

    # Validate every request's current Vercel token with Google STS before
    # reusing a short-lived service-account ID token from this deployment.
    now = time.monotonic()
    with _TOKEN_CACHE_LOCK:
        cached = _TOKEN_CACHE.get(cache_key)
        if cached and cached[1] > now:
            return cached[0]

    service_account_path = quote(service_account, safe="@.")
    iam_url = (
        "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/"
        f"{service_account_path}:generateIdToken"
    )
    try:
        iam_response = requests.post(
            iam_url,
            json={"audience": id_token_audience, "includeEmail": True},
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            timeout=(3, timeout),
            allow_redirects=False,
            stream=True,
        )
    except requests.RequestException as exc:
        raise CloudIdentityUnavailable("Google IAM Credentials service is unreachable.") from exc
    iam_data = _json_response(iam_response, "Google IAM Credentials")
    id_token = iam_data.get("token")
    if not isinstance(id_token, str) or len(id_token) < 100:
        raise CloudIdentityUnavailable("Google IAM Credentials did not return an ID token.")

    with _TOKEN_CACHE_LOCK:
        _TOKEN_CACHE[cache_key] = (id_token, time.monotonic() + _CACHE_SECONDS)
    return id_token


def cloud_scanner_request_headers(base_url: str, application_token: str, timeout: float) -> dict[str, str]:
    """Return headers for the scanner using bearer auth locally or Vercel OIDC in cloud."""
    mode = os.environ.get("RESCUEIQ_CLOUD_SCANNER_AUTH_MODE", "").strip().lower()
    if not mode:
        mode = "vercel_oidc" if (
            os.environ.get("VERCEL", "").strip() == "1"
            or os.environ.get("RESCUEIQ_ENV", "").strip().lower() == "production"
        ) else "bearer"
    if mode == "bearer":
        if (
            os.environ.get("VERCEL", "").strip() == "1"
            or os.environ.get("RESCUEIQ_ENV", "").strip().lower() == "production"
        ):
            raise CloudIdentityUnavailable("Static bearer-only scanner auth is not permitted in hosted production.")
        return {"Authorization": f"Bearer {application_token}"}
    if mode != "vercel_oidc":
        raise CloudIdentityUnavailable("Cloud scanner authentication mode is unsupported.")
    id_token = _google_id_token(timeout, base_url)
    return {
        "Authorization": f"Bearer {id_token}",
        "X-RescueIQ-Scanner-Token": application_token,
    }
