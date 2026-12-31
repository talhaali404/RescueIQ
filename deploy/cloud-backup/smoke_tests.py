"""Offline smoke tests for the cloud backup envelope and safety helpers."""
from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import main
import retention


class FakeKMS:
    def encrypt(self, request):
        return SimpleNamespace(
            ciphertext=b"wrapped:" + request["plaintext"],
            name=request["name"] + "/cryptoKeyVersions/1",
        )

    def decrypt(self, request):
        wrapped = request["ciphertext"]
        if not wrapped.startswith(b"wrapped:"):
            raise ValueError("invalid wrapped key")
        return SimpleNamespace(plaintext=wrapped[len(b"wrapped:"):])


class CloudBackupSmokeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="rescueiq-backup-smoke-")
        self.work = Path(self.temp.name)
        os.environ["RESCUEIQ_BACKUP_KMS_KEY_NAME"] = (
            "projects/test/locations/us/keyRings/test/cryptoKeys/rescueiq"
        )

    def tearDown(self):
        self.temp.cleanup()
        os.environ.pop("RESCUEIQ_BACKUP_KMS_KEY_NAME", None)

    def _archive(self):
        dump = b"synthetic-postgresql-custom-archive"
        manifest = {
            "format_version": 1,
            "backup_id": "backup-smoke-001",
            "source_project_ref": "testproject",
            "created_at": "2026-12-31T00:00:00+00:00",
            "database": {
                "format": "postgresql-custom",
                "schemas": ["public"],
                "file": "database.dump",
                "size": len(dump),
                "sha256": hashlib.sha256(dump).hexdigest(),
                "row_counts": {},
            },
            "evidence": [],
            "evidence_count": 0,
            "evidence_total_bytes": 0,
        }
        path = self.work / "test.tar.gz"
        with tarfile.open(path, "w:gz") as archive:
            info = tarfile.TarInfo("database.dump")
            info.size = len(dump)
            archive.addfile(info, io.BytesIO(dump))
            data = json.dumps(manifest, sort_keys=True).encode()
            info = tarfile.TarInfo("manifest.json")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
            info = tarfile.TarInfo("evidence")
            info.type = tarfile.DIRTYPE
            archive.addfile(info)
        return path

    def test_aes_gcm_envelope_round_trip_and_manifest(self):
        archive = self._archive()
        with patch.object(main.kms, "KeyManagementServiceClient", return_value=FakeKMS()):
            artifact, metadata = main.encrypt_archive(
                archive, "backup-smoke-001", "2026-12-31T00:00:00+00:00", "testproject"
            )
        with patch.object(
            main.subprocess,
            "run",
            return_value=SimpleNamespace(returncode=0, stdout="", stderr=""),
        ):
            manifest = main.verify_artifact(
                artifact, FakeKMS(), "testproject", self.work
            )
        self.assertEqual(manifest["backup_id"], "backup-smoke-001")
        self.assertEqual(manifest["database"]["row_counts"], {})
        self.assertEqual(metadata["encrypted_sha256"], main.sha256_file(artifact))

    def test_ciphertext_tampering_is_rejected(self):
        archive = self._archive()
        with patch.object(main.kms, "KeyManagementServiceClient", return_value=FakeKMS()):
            artifact, _ = main.encrypt_archive(
                archive, "backup-smoke-001", "2026-12-31T00:00:00+00:00", "testproject"
            )
        data = bytearray(artifact.read_bytes())
        data[-1] ^= 0x01
        artifact.write_bytes(data)
        with self.assertRaises(main.BackupFailure):
            main.verify_artifact(artifact, FakeKMS(), "testproject", self.work)

    def test_postgres_connection_requires_tls_and_password(self):
        args, env = main.parse_database_url(
            "postgresql://backup_user:secret@db.example.test:5432/rescueiq?sslmode=require"
        )
        self.assertEqual(args[0], "pg_dump")
        self.assertEqual(env["PGPASSWORD"], "secret")
        with self.assertRaises(main.BackupFailure):
            main.parse_database_url(
                "postgresql://backup_user:secret@db.example.test/rescueiq?sslmode=disable"
            )
        with self.assertRaises(main.BackupFailure):
            main.parse_database_url(
                "postgresql://backup_user@db.example.test/rescueiq?sslmode=require"
            )

    def test_evidence_path_rejects_traversal(self):
        root = self.work / "evidence"
        with self.assertRaises(main.BackupFailure):
            main.safe_evidence_path(root, "../../outside.txt")

    def test_retention_always_keeps_newest_recovery_point(self):
        records = [
            {"backup_id": "newest", "verified_at": "2026-12-31T00:00:00+00:00"},
            {"backup_id": "older", "verified_at": "2026-12-20T00:00:00+00:00"},
        ]
        keep = retention._retention_set(records, 1, 1, 1, 400)
        self.assertIn("newest", keep)


if __name__ == "__main__":
    unittest.main(verbosity=2)
