# Vercel Environment Matrix — RescueIQ

Inspection date: 2027-01-02. Only variable names, types and target scopes were inspected. Secret values were not decrypted or copied.

## Existing project

- Project: `rescueiq-command-center`
- Framework: Flask
- Function region: `bom1` (Mumbai)
- Team plan: Hobby
- Git deployment context: no linked projects returned. The existing project is not connected to `talhaali404/RescueIQ`.
- Do not create a duplicate project. The owner must connect the existing project to GitHub in Vercel Settings → Git.

## Existing variables and scopes

| Variable | Existing scope | Observation |
|---|---|---|
| `RESCUEIQ_DATABASE_URL` | Preview, Production (separate entries) | Values not decrypted; verify each points to the intended Supabase project/role |
| `SECRET_KEY` | Preview + Production (one shared entry) | Same secret is shared across environments; create separate preview/production secrets only after explicit credential-change approval |
| `CRON_SECRET` | Preview + Production (one shared entry) | Shared; rotate/split only after identifying all cron callers |
| `RESCUEIQ_CRON_SECRET` | Preview + Production (one shared entry) | Shared; review whether duplicate with CRON_SECRET is still required |
| `RESCUEIQ_ENV` | Preview + Production | Values not read |
| `RESCUEIQ_DEMO_MODE` | Preview + Production | Values not read |
| `RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT` | Preview + Production | Value not read; do not assume memory limiter is enabled or disabled |
| `RESCUEIQ_PUBLIC_BASE_URL` | Preview + Production (one shared entry) | Environment-specific callback/base URLs should be reviewed |
| `RESCUEIQ_EVIDENCE_STORAGE_PROVIDER` | Development, Preview, Production | Shared provider selection |
| `RESCUEIQ_EVIDENCE_S3_BUCKET` | Development, Preview, Production | One shared bucket value across environments; new object keys are now namespaced by Vercel environment, but this is not a substitute for separate bucket/database isolation or provider acceptance |
| `RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL` | Development, Preview, Production | Shared endpoint |
| `RESCUEIQ_EVIDENCE_S3_REGION` | Development, Preview, Production | Shared region |
| `RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID` | Development, Preview, Production (separate entries) | Values not read |
| `RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY` | Development, Preview, Production (separate entries) | Values not read |
| `RESCUEIQ_GATEWAY_SECRET` | Production | Shared secret for the configured origin gateway |
| `RESCUEIQ_SMTP_HOST`, `PORT`, `USERNAME`, `PASSWORD`, `FROM`, `USE_SSL` | Preview and Production (separate entries) | Current Vercel inventory contains all six names in both environments; secret values were not decrypted and SMTP delivery/authentication has not been verified |
| `GEMINI_API_KEY` | Preview, Production (separate entries) | Values not read |
| `RESCUEIQ_ADMIN_EMAIL`, `RESCUEIQ_ADMIN_PASSWORD` | Preview, Production (separate entries) | Values not read |

## Missing cloud-infrastructure variables

The current environment-name inventory does not include:

- `RESCUEIQ_CLOUD_SCANNER_URL`
- `RESCUEIQ_CLOUD_SCANNER_TOKEN`
- `RESCUEIQ_CLOUD_SCANNER_TIMEOUT`
- `RESCUEIQ_CLOUD_SCANNER_MAX_SIGNATURE_AGE_SECONDS`
- `RESCUEIQ_CLOUD_SCANNER_AUTH_MODE`
- `RESCUEIQ_GOOGLE_WIF_AUDIENCE`
- `RESCUEIQ_VERCEL_OIDC_AUDIENCE`
- `RESCUEIQ_GOOGLE_SERVICE_ACCOUNT_EMAIL`
- `RESCUEIQ_CLOUD_SCANNER_IAM_AUDIENCE`

Vercel's per-request OIDC token is supplied in the `x-vercel-oidc-token` request header after enabling OIDC in project Security settings; do not create a `VERCEL_OIDC_TOKEN` environment variable.
- `RESCUEIQ_RATE_LIMIT_STORAGE_URI`
- Cloud backup/replication/KMS configuration (these belong in Secret Manager for Cloud Run Jobs, not Vercel request functions)

No placeholder values were inserted. The cloud scanner is source-prepared but not provisioned; the shared PostgreSQL rate-limit migration is not applied.

## Evidence rescan scheduler variables (new source contract)

| Variable | Required scope | Purpose |
|---|---|---|
| `RESCUEIQ_EVIDENCE_CRON_SECRET` | Vercel Production (and a separately isolated Preview value if Preview scanning is enabled) | Dedicated 32+ character secret for the authenticated one-object evidence rescan endpoint |
| `RESCUEIQ_EVIDENCE_RESCAN_STALE_DAYS` | Vercel Production | Optional integer 1–3650; defaults to 30 days |

Supabase Vault must separately contain `rescueiq_evidence_cron_url` and `rescueiq_evidence_cron_secret` before migration 007 is applied. The Vault secret must match the Vercel server-side secret. Do not reuse the general escalation cron secret. These entries and environment variables have not been provisioned or modified.

## SLA escalation scheduler variables (new source contract)

Supabase Vault must separately contain `rescueiq_escalation_cron_url` (the exact HTTPS Vercel `/api/cron/escalations` URL) and `rescueiq_escalation_cron_secret` (the matching value configured as `RESCUEIQ_CRON_SECRET`, preferred by the existing route, or `CRON_SECRET`). Migration 008 schedules the Flask SLA/notification workflow once per minute and stores no secret literal in the cron command. Do not apply it until the deployed endpoint and Vault secret are configured and matched. No Vault entry or Vercel value was provisioned or changed by this source update.

## Required environment separation

Before any preview or production deployment:

1. Confirm the Preview and Production `RESCUEIQ_DATABASE_URL` entries point to the intended separate database projects/environments and use the approved connection role. Do not print or paste connection strings.
2. Split `SECRET_KEY`, cron secrets, and `RESCUEIQ_PUBLIC_BASE_URL` between Preview and Production after explicit authorization and after all callers are inventoried.
3. Use a separate private evidence bucket (or an explicitly isolated prefix with verified policies) for Preview; production evidence must never be mixed with preview data.
4. Keep S3 credentials server-only. They bypass Supabase Storage RLS and must never be placed in client bundles.
5. Configure the cloud scanner URL/token only after its Cloud Run service and ingress/auth model are approved.
6. Configure a shared PostgreSQL or managed distributed rate-limit backend before real production traffic; do not use per-instance memory counters.
7. Keep `RESCUEIQ_DEMO_MODE=0` for both hosted environments and verify the actual value in Vercel without disclosing secrets.

## Safe inspection boundaries

- No values were decrypted.
- No environment variable was created, changed, rotated, or deleted.
- No deployment was triggered.
- No production DNS, database, bucket, or cloud service was changed.


## 2027-01-02 read-only follow-up

- Re-inspected the existing `rescueiq-command-center` Vercel project and environment-variable metadata without decrypting secret values. All six SMTP variable names are present in both Preview and Production. This confirms configuration entries exist, not that credentials are valid or mail delivery works.
- The existing project is still not linked to `talhaali404/RescueIQ`; linking it may trigger a deployment and remains owner-authorized work only.
- New evidence object keys now include the Vercel deployment environment (`production`, `preview`, or `development`) beneath their existing private evidence prefix. This reduces accidental key collisions across environments but does not replace separate bucket/database isolation or cross-environment access testing.
