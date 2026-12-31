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
The endpoint is internet-reachable in this template and relies on a high-entropy
server-only bearer token; before real emergency use, add a reviewed ingress
control/rate-limiting strategy (prefer Vercel OIDC to Cloud Run IAM if the
application is updated to mint and send the corresponding Google identity
token). Never expose the token to browsers or Android clients.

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

After deployment, configure Vercel server-side environment variables:

- `RESCUEIQ_CLOUD_SCANNER_URL=https://YOUR_CLOUD_RUN_SERVICE_URL`
- `RESCUEIQ_CLOUD_SCANNER_TOKEN` — same high-entropy token, stored as a Vercel secret.
- `RESCUEIQ_CLOUD_SCANNER_TIMEOUT=20`
- `RESCUEIQ_CLOUD_SCANNER_MAX_SIGNATURE_AGE_SECONDS=604800`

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
