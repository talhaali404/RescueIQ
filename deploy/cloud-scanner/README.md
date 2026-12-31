 > **NON-TARGET / DO NOT PROVISION:** This Cloud Run scanner is outside the approved Vercel + Supabase-only production boundary. It is retained as a historical/source experiment only. Do not create GCP resources, configure Vercel to depend on it, or treat it as the approved production scanner. Current status and fail-closed behavior: [Cloud-Native Production Architecture](../../docs/CLOUD_NATIVE_PRODUCTION_ARCHITECTURE.md).

# RescueIQ Cloud Malware Scanner

This container implements the authenticated HTTPS contract consumed by
`organization_network.py`:

- `GET /health` — authenticated readiness and ClamAV signature metadata.
- `GET /startup` — generic readiness endpoint for the Cloud Run startup/liveness probe.
- `POST /v1/scan` — authenticated raw-byte scan. Requires
  `Content-Type: application/octet-stream` and
  `X-RescueIQ-SHA256`. Returns `CLEAN` or `INFECTED` only when ClamAV
  provides a definitive verdict.

The service does not persist uploaded files. It enforces a 3 MiB maximum,
checks the caller's SHA-256 against the exact received bytes, keeps ClamAV on
a private Unix socket, limits concurrent scans, and fails closed if ClamAV or
its signature database is unavailable or stale.

## Cloud-only deployment target

The included `service.yaml` is a Google Cloud Run service template. It is a
source artifact only: no Google Cloud project, Artifact Registry repository,
Secret Manager secret, service, IAM binding, or billable resource has been
created.

The template intentionally requests:

- 2 vCPU and 4 GiB RAM. ClamAV can require substantial memory; the official
  ClamAV container guidance recommends 4 GiB for daemon workloads.
- One minimum instance and CPU always allocated so FreshClam can refresh
  signatures while the service is idle.
- Maximum five instances and four concurrent requests per instance.
- A 120-second request timeout and readiness probes.
- A Secret Manager-backed 256-bit-or-stronger bearer token.

This profile incurs ongoing Cloud Run/Artifact Registry/Secret Manager costs.
Do not deploy or provision it until the owner approves the provider and cost.
Cloud Run IAM authentication must remain enabled; do not grant `allUsers` the
Invoker role for production. The Flask adapter now exchanges the current Vercel Function OIDC request token
through Vercel's custom-audience endpoint, Google STS and IAM Credentials, then
sends a Cloud Run ID token plus a second scanner application token. The WIF
pool/provider, attribute condition, service-account bindings and Vercel OIDC
setting still require owner provisioning; see `VERCEL_GCP_WIF.md`. Grant the
dedicated Vercel invoker identity only `roles/run.invoker` on this scanner
service. Never grant `allUsers` Invoker or expose either token to browsers or
Android clients.

## Build and release

Use a trusted cloud build runner (not the developer PC) and pin the resulting
image by immutable digest before updating the Cloud Run service. Build context:

```sh
gcloud builds submit --tag REGION-docker.pkg.dev/PROJECT_ID/ARTIFACT_REPOSITORY/rescueiq-cloud-scanner:RELEASE_TAG deploy/cloud-scanner
```

Before deployment, create the Artifact Registry repository and Secret Manager
secret through an approved infrastructure change. Grant the Cloud Run runtime
service account access only to that secret. Do not put the token in a Docker
build argument, image layer, YAML literal, source file, or command history.

Create the dedicated Cloud Run runtime service account and grant it Secret Manager
Secret Accessor only on the scanner token secret. Configure Cloud Run IAM so
only the Vercel federated service identity can invoke the service. The adapter
is implemented; the external WIF provider and IAM bindings remain blockers.

Before applying the template, render a concrete manifest in the approved cloud
release runner. The renderer refuses mutable image tags, invalid project or
region identifiers, cross-project runtime identities, and unresolved template
placeholders. It does not create or deploy resources:

```sh
export GOOGLE_CLOUD_PROJECT="YOUR_PROJECT_ID"
export GOOGLE_CLOUD_REGION="YOUR_REGION"
export ARTIFACT_REGISTRY_REPOSITORY="YOUR_REPOSITORY"
export RESCUEIQ_SCANNER_IMAGE_DIGEST="sha256:YOUR_64_HEX_DIGEST"
export RESCUEIQ_SCANNER_RUNTIME_SERVICE_ACCOUNT="YOUR_RUNTIME_SA@YOUR_PROJECT_ID.iam.gserviceaccount.com"
python deploy/cloud-scanner/render_service.py /workspace/release/rescueiq-cloud-scanner.yaml
```

Review the rendered YAML and image digest before any deployment. A future
approved release may apply it with `gcloud run services replace`; that command
is intentionally not run by this workflow. The renderer's input validation is
covered by `test_render_service.py` and Cloud Infrastructure CI.

After deployment and WIF integration, configure Vercel server-side environment variables:

- `RESCUEIQ_CLOUD_SCANNER_URL=https://YOUR_CLOUD_RUN_SERVICE_URL`
- `RESCUEIQ_CLOUD_SCANNER_TOKEN` — same high-entropy token, stored as a Vercel secret.
- `RESCUEIQ_CLOUD_SCANNER_TIMEOUT=20`
- `RESCUEIQ_CLOUD_SCANNER_MAX_SIGNATURE_AGE_SECONDS=604800`
- `RESCUEIQ_CLOUD_SCANNER_AUTH_MODE=vercel_oidc`
- `RESCUEIQ_GOOGLE_WIF_AUDIENCE` — Google WIF provider resource name.
- `RESCUEIQ_VERCEL_OIDC_AUDIENCE=https://rescueiq-cloud-scanner`
- `RESCUEIQ_GOOGLE_SERVICE_ACCOUNT_EMAIL` — Preview/Production invoker identity.
- `RESCUEIQ_CLOUD_SCANNER_IAM_AUDIENCE` — exact Cloud Run service URL.

Keep these values separate for preview and production. Never expose them as
public/client environment variables. The Vercel application continues to
reject uploads if the scanner is absent, unhealthy, stale, or returns an
indeterminate verdict.

## Operational requirements

- Monitor Cloud Run instance restarts, CPU/memory, 5xx responses, FreshClam
  update failures, and signature age.
- Alert if authenticated `/health` fails or signatures exceed the configured
  maximum age. No scan is approved when the scanner is not ready.
- Rotate the token by staging a second secret version, updating Vercel
  environment secrets, verifying both sides, then retiring the old version.
- Run EICAR positive and known-clean synthetic test cases in a non-production
  environment before enabling evidence approvals.
- Review ClamAV signature update terms/rate limits and container base-image
  updates before production release.

## Status

- Implemented in source; not built, deployed, provisioned, or runtime-verified.
- No third-party cloud scanner credentials have been created.
- No evidence upload has been scanned by this service yet.


See [VERCEL_GCP_WIF.md](VERCEL_GCP_WIF.md) for the exact Vercel Function → Google Cloud Run IAM federation flow and required environment variables. The root `vercel.json` includes `*.py`, so the new `rescueiq_cloud_auth.py` module is included in the Flask function bundle.
