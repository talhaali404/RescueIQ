"""Render the Cloud Run scanner manifest from explicit, validated release inputs.

Run in an approved cloud build/release runner. This helper does not provision
resources or deploy the service; it only produces a concrete YAML manifest.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

TEMPLATE = Path(__file__).with_name("service.yaml")
PROJECT_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
REGION_RE = re.compile(r"^[a-z]+-[a-z]+[0-9]$")
REPOSITORY_RE = re.compile(r"^[a-z][a-z0-9-]{1,62}$")
SERVICE_ACCOUNT_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")


def render(environment: dict[str, str]) -> str:
    project = environment.get("GOOGLE_CLOUD_PROJECT", "").strip()
    region = environment.get("GOOGLE_CLOUD_REGION", "").strip()
    repository = environment.get("ARTIFACT_REGISTRY_REPOSITORY", "").strip()
    digest = environment.get("RESCUEIQ_SCANNER_IMAGE_DIGEST", "").strip()
    service_account = environment.get("RESCUEIQ_SCANNER_RUNTIME_SERVICE_ACCOUNT", "").strip()

    if not PROJECT_RE.fullmatch(project):
        raise ValueError("GOOGLE_CLOUD_PROJECT must be a valid Google Cloud project ID.")
    if not REGION_RE.fullmatch(region):
        raise ValueError("GOOGLE_CLOUD_REGION must be a valid region such as asia-south1.")
    if not REPOSITORY_RE.fullmatch(repository):
        raise ValueError("ARTIFACT_REGISTRY_REPOSITORY is invalid.")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("RESCUEIQ_SCANNER_IMAGE_DIGEST must be an immutable sha256 digest.")
    account_match = re.fullmatch(
        r"([a-z][a-z0-9-]{4,28}[a-z0-9])@" + re.escape(project) + r"\.iam\.gserviceaccount\.com",
        service_account,
    )
    if not account_match or not SERVICE_ACCOUNT_RE.fullmatch(account_match.group(1)):
        raise ValueError("Runtime service account must belong to the selected project.")

    template = TEMPLATE.read_text(encoding="utf-8")
    rendered = (
        template.replace("REGION-docker.pkg.dev/PROJECT_ID/ARTIFACT_REPOSITORY/rescueiq-cloud-scanner:RELEASE_TAG",
                         f"{region}-docker.pkg.dev/{project}/{repository}/rescueiq-cloud-scanner@{digest}")
        .replace("rescueiq-cloud-scanner@PROJECT_ID.iam.gserviceaccount.com", service_account)
    )
    if re.search(r"\b(?:PROJECT_ID|ARTIFACT_REPOSITORY|RELEASE_TAG)\b|REGION-docker\.pkg\.dev", rendered):
        raise ValueError("Rendered manifest still contains an unresolved deployment placeholder.")
    return rendered


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python render_service.py OUTPUT_PATH", file=sys.stderr)
        return 2
    output = Path(sys.argv[1])
    if output.exists():
        print("Refusing to overwrite an existing manifest.", file=sys.stderr)
        return 2
    try:
        rendered = render(os.environ)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered, encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"Manifest render failed: {exc}", file=sys.stderr)
        return 1
    print(f"Rendered Cloud Run manifest: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
