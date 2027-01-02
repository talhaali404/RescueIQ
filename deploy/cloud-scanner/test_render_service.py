import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_service import render


class RenderServiceTests(unittest.TestCase):
    def setUp(self):
        self.environment = {
            "GOOGLE_CLOUD_PROJECT": "rescueiq-prod1",
            "GOOGLE_CLOUD_REGION": "asia-south1",
            "ARTIFACT_REGISTRY_REPOSITORY": "rescueiq-artifacts",
            "RESCUEIQ_SCANNER_IMAGE_DIGEST": "sha256:" + "a" * 64,
            "RESCUEIQ_SCANNER_RUNTIME_SERVICE_ACCOUNT": (
                "rescueiq-scanner@rescueiq-prod1.iam.gserviceaccount.com"
            ),
        }

    def test_renders_immutable_digest_and_project_service_account(self):
        rendered = render(self.environment)
        self.assertIn(
            "asia-south1-docker.pkg.dev/rescueiq-prod1/rescueiq-artifacts/"
            "rescueiq-cloud-scanner@sha256:" + "a" * 64,
            rendered,
        )
        self.assertIn(
            "serviceAccountName: rescueiq-scanner@rescueiq-prod1.iam.gserviceaccount.com",
            rendered,
        )
        self.assertNotIn("PROJECT_ID", rendered)
        self.assertNotIn("RELEASE_TAG", rendered)

    def test_rejects_mutable_image_tag(self):
        self.environment["RESCUEIQ_SCANNER_IMAGE_DIGEST"] = "latest"
        with self.assertRaises(ValueError):
            render(self.environment)

    def test_rejects_cross_project_service_account(self):
        self.environment["RESCUEIQ_SCANNER_RUNTIME_SERVICE_ACCOUNT"] = (
            "rescueiq-scanner@another-project.iam.gserviceaccount.com"
        )
        with self.assertRaises(ValueError):
            render(self.environment)

    def test_rejects_invalid_region(self):
        self.environment["GOOGLE_CLOUD_REGION"] = "asia-south"
        with self.assertRaises(ValueError):
            render(self.environment)


if __name__ == "__main__":
    unittest.main(verbosity=2)
