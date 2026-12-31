import importlib.util
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_network_readiness.py"
SPEC = importlib.util.spec_from_file_location("network_readiness", MODULE_PATH)
readiness = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(readiness)


def test_database_security_preflight_requires_database_url(monkeypatch):
    monkeypatch.delenv("RESCUEIQ_DATABASE_URL", raising=False)
    ok, detail = readiness.check_database_security()
    assert not ok
    assert "not configured" in detail


def test_database_security_preflight_detects_mutable_search_path(monkeypatch):
    class FakeCursor:
        def fetchone(self):
            return (False,)

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, *_args):
            return FakeCursor()

    monkeypatch.setenv("RESCUEIQ_DATABASE_URL", "postgresql://test")
    monkeypatch.setattr(
        readiness.psycopg, "connect", lambda *args, **kwargs: FakeConnection()
    )
    ok, detail = readiness.check_database_security()
    assert not ok
    assert "mutable search_path" in detail


def test_database_security_preflight_accepts_pinned_search_path(monkeypatch):
    class FakeCursor:
        def fetchone(self):
            return (True,)

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, *_args):
            return FakeCursor()

    monkeypatch.setenv("RESCUEIQ_DATABASE_URL", "postgresql://test")
    monkeypatch.setattr(
        readiness.psycopg, "connect", lambda *args, **kwargs: FakeConnection()
    )
    ok, detail = readiness.check_database_security()
    assert ok
    assert "pinned" in detail


def test_supabase_storage_preflight_uses_project_region_and_path_style(monkeypatch):
    called = {}

    class FakeS3:
        def head_bucket(self, **kwargs):
            called["bucket"] = kwargs["Bucket"]

    monkeypatch.setenv("RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", "supabase")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_BUCKET", "private-evidence")
    monkeypatch.setenv(
        "RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL",
        "https://gacxujtqebnqhdrrmorm.storage.supabase.co/storage/v1/s3",
    )
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_REGION", "ap-south-1")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID", "test-access")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY", "test-secret")

    def fake_client(**kwargs):
        called.update(kwargs)
        return FakeS3()

    monkeypatch.setattr(readiness.boto3, "client", fake_client)
    ok, detail = readiness.check_storage()
    assert ok
    assert "HeadBucket" in detail
    assert called["region_name"] == "ap-south-1"
    assert called["config"].s3["addressing_style"] == "path"
    assert called["bucket"] == "private-evidence"


def test_storage_preflight_rejects_non_supabase_providers(monkeypatch):
    for provider in ("aws", "s3", "r2", ""):
        monkeypatch.setenv("RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", provider)
        monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_BUCKET", "private-evidence")
        ok, detail = readiness.check_storage()
        assert not ok
        assert "Supabase Storage" in detail


def test_supabase_storage_preflight_requires_region_and_endpoint(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", "supabase")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_BUCKET", "private-evidence")
    monkeypatch.setenv(
        "RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL",
        "https://example.storage.supabase.co/storage/v1/s3",
    )
    monkeypatch.delenv("RESCUEIQ_EVIDENCE_S3_REGION", raising=False)
    ok, detail = readiness.check_storage()
    assert not ok
    assert "region" in detail.lower()


def test_storage_preflight_rejects_noncanonical_or_insecure_endpoint(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", "supabase")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_BUCKET", "private-evidence")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_REGION", "ap-south-1")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID", "test-access")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY", "test-secret")
    monkeypatch.setenv(
        "RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL",
        "http://gacxujtqebnqhdrrmorm.storage.supabase.co/storage/v1/s3",
    )
    ok, detail = readiness.check_storage()
    assert not ok
    assert "HTTPS" in detail


def test_cloud_scanner_preflight_fails_closed_when_unconfigured(monkeypatch):
    for key in (
        "RESCUEIQ_CLOUD_SCANNER_URL",
        "RESCUEIQ_CLOUD_SCANNER_TOKEN",
    ):
        monkeypatch.delenv(key, raising=False)
    ok, detail = readiness.check_cloud_scanner_configuration()
    assert not ok
    assert "not configured" in detail


def test_optional_graphhopper_routing_does_not_block_readiness(monkeypatch):
    monkeypatch.delenv("RESCUEIQ_GRAPHHOPPER_API_KEY", raising=False)
    ok, detail = readiness.check_optional_routing()
    assert ok
    assert "optional" in detail
    assert "unavailable" in detail


def test_configured_graphhopper_routing_is_reported_without_live_claim(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_GRAPHHOPPER_API_KEY", "test-key")
    ok, detail = readiness.check_optional_routing()
    assert ok
    assert "not verified" in detail


def test_realtime_gateway_is_optional_when_rest_polling_is_available(monkeypatch):
    for key in (
        "RESCUEIQ_REALTIME_REDIS_URL",
        "RESCUEIQ_REALTIME_WS_URL",
        "RESCUEIQ_REALTIME_TICKET_SECRET",
        "RESCUEIQ_REALTIME_ALLOWED_ORIGINS",
    ):
        monkeypatch.delenv(key, raising=False)
    ok, detail = readiness.check_realtime()
    assert ok
    assert "REST polling fallback" in detail
