# Vercel Functions → Google Cloud Run IAM via Workload Identity Federation

This is the required production authentication path for the cloud ClamAV service. Do not grant `allUsers` the Cloud Run Invoker role. The Flask function authenticates to Cloud Run as a dedicated Google service account using the Vercel Function's per-request OIDC token; no service-account JSON key is created or stored.

## Token flow

1. Vercel OIDC is enabled in the existing Vercel project's Settings → Security.
2. Vercel adds the signed function token to the incoming request as `x-vercel-oidc-token`.
3. RescueIQ exchanges it at `https://oidc.vercel.com/~token` for the custom audience `https://rescueiq-cloud-scanner`.
4. Google STS validates the token against the Workload Identity Federation provider and returns a short-lived federated access token.
5. IAM Credentials mints a short-lived Google ID token for the exact Cloud Run scanner service URL.
6. The Flask request sends that ID token in `Authorization` (Cloud Run IAM) and the independent scanner application secret in `X-RescueIQ-Scanner-Token` (container-level second factor).
7. The Cloud Run service accepts only the dedicated Vercel invoker service account. The scanner container validates the second factor before health or scan operations.

The Vercel OIDC token is read from the current request header, never from a hardcoded environment value. The Google ID token is cached in process memory for at most 45 minutes, but each invocation still exchanges its current Vercel token with Google STS so the provider's owner/project/environment conditions are checked.

## Vercel OIDC provider settings

For Vercel Function tokens, use the team issuer:

`https://oidc.vercel.com/TEAM_SLUG`

The Vercel custom-audience exchange endpoint is `https://oidc.vercel.com/~token`. The requested audience must be a non-Vercel HTTPS audience such as:

`https://rescueiq-cloud-scanner`

Configure the Google Workload Identity Provider with:

- Issuer URI: `https://oidc.vercel.com/TEAM_SLUG`
- Allowed audience: `https://rescueiq-cloud-scanner`
- Attribute mappings:
  - `google.subject=assertion.sub`
  - `attribute.owner_id=assertion.owner_id`
  - `attribute.project_id=assertion.project_id`
  - `attribute.environment=assertion.environment`

Use an attribute condition that matches the exact Vercel owner/team ID and existing project ID and allows only the intended deployment environments. For example, production should require `assertion.environment == "production"`; preview should be explicitly allowed only if preview scanning is needed. Do not trust every project in the team.

## Google IAM identities

Create separate invoker service accounts for Preview and Production if both environments need scanner access. For each service account:

- Grant the matching WIF principal only the permission needed to mint an ID token for that service account (grant at the service-account resource, not project-wide).
- Grant the service account `roles/run.invoker` on only the RescueIQ Cloud Run scanner service.
- Do not grant project Editor, Cloud Run Admin, Secret Manager access, database access, or KMS permissions to the invoker identity.

The Cloud Run scanner runtime service account is a different identity. It receives Secret Manager Secret Accessor only on the scanner's own token secret. Do not reuse the Vercel invoker identity as the container runtime identity.

## Vercel environment configuration

Set these server-side variables separately for Preview and Production:

- `RESCUEIQ_CLOUD_SCANNER_AUTH_MODE=vercel_oidc`
- `RESCUEIQ_GOOGLE_WIF_AUDIENCE` — full Google WIF provider resource audience
- `RESCUEIQ_VERCEL_OIDC_AUDIENCE=https://rescueiq-cloud-scanner`
- `RESCUEIQ_GOOGLE_SERVICE_ACCOUNT_EMAIL` — environment-specific invoker service account
- `RESCUEIQ_CLOUD_SCANNER_IAM_AUDIENCE` — exact Cloud Run service URL
- `RESCUEIQ_CLOUD_SCANNER_URL` — exact HTTPS Cloud Run service URL
- `RESCUEIQ_CLOUD_SCANNER_TOKEN` — separate high-entropy application secret

Vercel supplies `x-vercel-oidc-token` automatically after OIDC is enabled. Do not create an environment variable named `VERCEL_OIDC_TOKEN`, paste a Vercel token into settings, or log the token. The app must never expose these headers or values to the browser/Android clients.

## Acceptance checks

In an authorized Preview environment:

1. Confirm the Vercel OIDC header is present without logging its value.
2. Confirm Google STS accepts the exact project/environment claims.
3. Confirm IAM Credentials returns an ID token for the exact Cloud Run URL.
4. Confirm the scanner returns health 200 when both Cloud Run IAM and application token are valid.
5. Confirm missing/invalid Vercel token, wrong audience, wrong project, wrong environment, wrong service account, and wrong scanner token are rejected.
6. Confirm no `allUsers` Invoker binding exists.
7. Repeat in Production after separate approval.

No WIF pool/provider, service account, IAM binding, Vercel OIDC setting, secret or deployment was changed by this source work.

References:
- [Vercel OIDC reference](https://vercel.com/docs/oidc/reference)
- [Vercel secure backend access](https://vercel.com/docs/oidc/api)
- [Google Cloud Workload Identity Federation](https://cloud.google.com/iam/docs/workload-identity-federation)
- [Cloud Run IAM](https://cloud.google.com/run/docs/authenticating/service-to-service)
