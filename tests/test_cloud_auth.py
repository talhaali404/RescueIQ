import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from flask import Flask

import rescueiq_cloud_auth as auth


def _response(payload):
    body = json.dumps(payload).encode()
    return SimpleNamespace(
        status_code=200,
        content=body,
        headers={"Content-Type": "application/json"},
        iter_content=lambda chunk_size: iter((body,)),
        close=lambda: None,
        json=lambda: payload,
    )


def _configure_wif(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_CLOUD_SCANNER_AUTH_MODE", "vercel_oidc")
    monkeypatch.setenv(
        "RESCUEIQ_GOOGLE_WIF_AUDIENCE",
        "//iam.googleapis.com/projects/123456/locations/global/workloadIdentityPools/rescueiq/providers/vercel",
    )
    monkeypatch.setenv("RESCUEIQ_VERCEL_OIDC_AUDIENCE", "https://rescueiq-cloud-scanner")
    monkeypatch.setenv(
        "RESCUEIQ_GOOGLE_SERVICE_ACCOUNT_EMAIL",
        "rescueiq-scanner-invoker@example-project.iam.gserviceaccount.com",
    )
    monkeypatch.setenv(
        "RESCUEIQ_CLOUD_SCANNER_IAM_AUDIENCE",
        "https://rescueiq-scanner-abc.run.app",
    )
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("VERCEL_PROJECT_ID", "prj_rescueiq")
    monkeypatch.setenv("VERCEL_DEPLOYMENT_ID", "dpl_rescueiq")
    auth._TOKEN_CACHE.clear()


def test_local_bearer_mode_uses_application_token(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_CLOUD_SCANNER_AUTH_MODE", "bearer")
    monkeypatch.setenv("RESCUEIQ_ENV", "development")
    monkeypatch.delenv("VERCEL", raising=False)
    headers = auth.cloud_scanner_request_headers(
        "https://scanner.example.test", "local-test-secret", 5
    )
    assert headers == {"Authorization": "Bearer local-test-secret"}


def test_hosted_production_rejects_static_bearer_mode(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_CLOUD_SCANNER_AUTH_MODE", "bearer")
    monkeypatch.setenv("RESCUEIQ_ENV", "production")
    monkeypatch.delenv("VERCEL", raising=False)
    with pytest.raises(auth.CloudIdentityUnavailable):
        auth.cloud_scanner_request_headers(
            "https://scanner.example.test", "local-test-secret", 5
        )


def test_vercel_oidc_exchange_and_short_lived_id_token_cache(monkeypatch):
    _configure_wif(monkeypatch)
    fake_post = Mock(side_effect=[
        _response({"token": "v" * 200}),
        _response({"access_token": "a" * 200}),
        _response({"token": "i" * 200}),
        _response({"token": "v" * 200}),
        _response({"access_token": "a" * 200}),
    ])
    monkeypatch.setattr(auth.requests, "post", fake_post)
    app = Flask(__name__)
    oidc_header = "a" * 120 + "." + "b" * 120 + "." + "c" * 120
    with app.test_request_context(
        "/evidence",
        headers={"x-vercel-oidc-token": oidc_header},
    ):
        first = auth.cloud_scanner_request_headers(
            "https://scanner-abc.run.app", "application-secret", 5
        )
        second = auth.cloud_scanner_request_headers(
            "https://scanner-abc.run.app", "application-secret", 5
        )
    assert first["Authorization"] == "Bearer " + "i" * 200
    assert first["X-RescueIQ-Scanner-Token"] == "application-secret"
    assert second == first
    # Each invocation validates its current Vercel token with Vercel + STS;
    # IAM Credentials is called only when the cached ID token needs minting.
    assert fake_post.call_count == 5


def test_vercel_oidc_requires_current_request_token(monkeypatch):
    _configure_wif(monkeypatch)
    app = Flask(__name__)
    with app.test_request_context("/evidence"):
        with pytest.raises(auth.CloudIdentityUnavailable):
            auth.cloud_scanner_request_headers(
                "https://scanner-abc.run.app", "application-secret", 5
            )


def test_vercel_oidc_rejects_non_https_or_vercel_custom_audience(monkeypatch):
    _configure_wif(monkeypatch)
    monkeypatch.setenv("RESCUEIQ_VERCEL_OIDC_AUDIENCE", "https://example.vercel.com")
    app = Flask(__name__)
    oidc_header = "a" * 120 + "." + "b" * 120 + "." + "c" * 120
    with app.test_request_context("/evidence", headers={"x-vercel-oidc-token": oidc_header}):
        with pytest.raises(auth.CloudIdentityUnavailable):
            auth.cloud_scanner_request_headers(
                "https://scanner-abc.run.app", "application-secret", 5
            )

@pytest.mark.parametrize(
    "hostname",
    ["vercel.com", "VERCEL.COM", "vercel.com.", "example.vercel.com", "deep.example.vercel.com"],
)
def test_vercel_oidc_rejects_vercel_owned_audience_hosts(hostname):
    assert auth._is_vercel_host(hostname)


@pytest.mark.parametrize(
    "hostname",
    ["example.com", "notvercel.com", "vercel.com.example.org", "example-vercel.com"],
)
def test_vercel_oidc_allows_unrelated_audience_hosts(hostname):
    assert not auth._is_vercel_host(hostname)
