import importlib.util
from datetime import datetime, timezone
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_network_readiness.py"
SPEC = importlib.util.spec_from_file_location("network_readiness", MODULE_PATH)
readiness = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(readiness)


class _FakeClamAV:
    def __init__(self, response):
        self.response = response
        self.sent = b""

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def settimeout(self, _timeout):
        pass

    def sendall(self, data):
        self.sent += data

    def recv(self, _size):
        return self.response


def test_clamav_preflight_uses_ping_and_requires_pong(monkeypatch):
    ping = _FakeClamAV(b"PONG\\0")
    built = datetime.now(timezone.utc).strftime("%a %b %d %H:%M:%S %Y")
    version = _FakeClamAV(f"ClamAV 1.4.0/12345/{built}\\0".encode())
    connections = iter([ping, version])
    monkeypatch.setenv("RESCUEIQ_CLAMAV_HOST", "clamav.internal")
    monkeypatch.setenv("RESCUEIQ_CLAMAV_PORT", "3310")
    monkeypatch.setattr(readiness.socket, "create_connection", lambda *_a, **_k: next(connections))
    ok, detail = readiness.check_clamav()
    assert ok
    assert "PING/PONG" in detail
    assert ping.sent == b"zPING\\0"
    assert version.sent == b"zVERSION\\0"


def test_clamav_preflight_fails_closed_when_unconfigured(monkeypatch):
    monkeypatch.delenv("RESCUEIQ_CLAMAV_HOST", raising=False)
    ok, detail = readiness.check_clamav()
    assert not ok
    assert "missing" in detail


def test_storage_preflight_checks_private_bucket_without_exposing_credentials(monkeypatch):
    called = {}

    class FakeS3:
        def head_bucket(self, **kwargs):
            called.update(kwargs)

    monkeypatch.setenv("RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", "r2")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_BUCKET", "private-evidence")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL", "https://account.r2.cloudflarestorage.com")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID", "test-access")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY", "test-secret")
    monkeypatch.setattr(readiness.boto3, "client", lambda **_kwargs: FakeS3())
    ok, detail = readiness.check_storage()
    assert ok
    assert "HeadBucket" in detail
    assert called == {"Bucket": "private-evidence"}


def test_storage_preflight_rejects_insecure_endpoint(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", "r2")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_BUCKET", "private-evidence")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL", "http://insecure.example")
    ok, detail = readiness.check_storage()
    assert not ok
    assert "HTTPS" in detail

def test_clamav_preflight_rejects_invalid_port_and_timeout(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_CLAMAV_HOST", "clamav.internal")
    monkeypatch.setenv("RESCUEIQ_CLAMAV_PORT", "70000")
    monkeypatch.setenv("RESCUEIQ_CLAMAV_TIMEOUT", "10")
    ok, detail = readiness.check_clamav()
    assert not ok
    assert "invalid" in detail

    monkeypatch.setenv("RESCUEIQ_CLAMAV_PORT", "3310")
    monkeypatch.setenv("RESCUEIQ_CLAMAV_TIMEOUT", "0")
    ok, detail = readiness.check_clamav()
    assert not ok
    assert "invalid" in detail


def test_storage_preflight_rejects_partial_credentials(monkeypatch):
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_STORAGE_PROVIDER", "s3")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_BUCKET", "private-evidence")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_REGION", "us-east-1")
    monkeypatch.setenv("RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID", "test-access")
    monkeypatch.delenv("RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY", raising=False)
    ok, detail = readiness.check_storage()
    assert not ok
    assert "both S3 credentials" in detail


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
