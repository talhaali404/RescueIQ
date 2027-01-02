# RescueIQ evidence malware scanning — cloud-only production boundary

## Production rule

Production evidence scanning must run entirely in approved cloud infrastructure. The developer's PC, Windows Task Scheduler, local Docker, local ClamAV, and local Python workers are not production dependencies.

The existing rescan_organization_evidence.py, evidence_worker_loop.py, and Docker Compose files are local-development/self-hosting artifacts only. Do not configure Vercel production to use deferred_local.

## Current implementation state

- Vercel uploads are limited to 3 MiB to remain under the Function request-body limit.
- Evidence objects use a private Supabase Storage bucket; the connected Supabase project currently has a private bucket named rescueiq-organization-evidence.
- The application validates PDF/JPEG/PNG signatures, structure, size, and SHA-256 before storage.
- The scan lifecycle supports UNKNOWN, CLEAN, and QUARANTINED states, claim leases, integrity checks, and fail-closed approval/download behavior.
- The current scanner implementation supports local ClamAV for development and a provider-neutral authenticated HTTPS cloud-scanner API adapter.
- The cloud adapter requires RESCUEIQ_CLOUD_SCANNER_URL and a server-only RESCUEIQ_CLOUD_SCANNER_TOKEN. It validates HTTPS, scanner verdict, SHA-256 binding, signature version, and signature freshness.
- deferred_local is rejected in Vercel and production. The default inline mode uses the cloud adapter when configured; otherwise it fails closed when no local scanner is reachable.
- No cloud scanner endpoint/provider is currently configured and no scanner service is deployed.

Until an approved cloud scanner is configured, production evidence uploads must fail closed with a service-unavailable response. Do not mark evidence CLEAN or allow approval/download as a workaround.

## Required cloud architecture

1. Private quarantine: upload evidence to the existing private Supabase Storage bucket under an organization-scoped pending prefix. Never use a public bucket or public object URL.
2. Database job state: create an idempotent scan job/claim record with bounded retries, lease expiry, attempt count, object key, organization ID, expected byte length, SHA-256, and audit metadata.
3. Cloud scheduler: invoke a managed Edge Function or approved cloud job runner from Supabase Cron. The current Supabase project has pg_cron, pg_net, and Vault installed; it currently has no Edge Functions deployed.
4. Cloud scanner: call a privacy-approved managed malware scanning API or an isolated cloud-hosted ClamAV service over authenticated HTTPS. The provider must support file scanning, explicit verdicts, signature/build freshness, bounded request size, and a documented privacy/data-retention posture.
5. Integrity verification: the worker must download the exact private object, verify byte length and SHA-256, scan those exact bytes, and bind the verdict to the object hash and scanner signature version.
6. Fail closed: scanner timeout, authentication failure, stale signatures, malformed response, storage failure, or job conflict must leave evidence UNKNOWN/QUARANTINED and unavailable.
7. Promotion: only a verified CLEAN verdict may move/copy the object into the normal private evidence prefix and atomically update the database record. Delete the pending object only after the metadata transaction commits.
8. Audit and monitoring: record scanner/provider, signature version, object hash, attempt, timestamps, verdict, and failure reason without logging file contents or credentials. Alert on repeated failures and stale queues.

## Vercel + Supabase Cron path (source-prepared; not provisioned)

A cloud-only scheduler path is now implemented in source without requiring the local worker container:

- Vercel exposes `POST /api/cron/evidence-rescan`. It requires the dedicated server-only `RESCUEIQ_EVIDENCE_CRON_SECRET` (minimum 32 characters), processes at most one due evidence object per request, and returns a retryable failure when the scanner is unavailable or a scan claim conflicts.
- The endpoint reuses the existing claim-fenced `rescan_one` implementation, so it verifies stored object length and SHA-256, scans exact bytes, promotes only CLEAN objects and retains quarantine/fail-closed behavior.
- `vercel.json` includes `scripts/**` so the shared rescan worker module is bundled with the Flask Function.
- Migration `migrations/postgresql/007_schedule_cloud_evidence_rescan.sql` prepares a one-minute Supabase Cron job using `pg_cron`, `pg_net` and Vault. It reads the URL and secret at invocation time from Vault entries named `rescueiq_evidence_cron_url` and `rescueiq_evidence_cron_secret`; no secret is embedded in the migration or cron command.
- Set `RESCUEIQ_EVIDENCE_CRON_SECRET` in Vercel and store the matching high-entropy value plus the exact HTTPS endpoint URL in Supabase Vault before applying migration 007. The stale-rescan interval is controlled by `RESCUEIQ_EVIDENCE_RESCAN_STALE_DAYS` (default 30).
- The route and migration are source-prepared only. They have not been deployed, configured, applied or runtime-verified. The scanner provider/URL/token and signature freshness settings are still external prerequisites. Until those are configured, scans fail closed and evidence remains unavailable.

Each invocation handles one object to stay within the 60-second Vercel Function budget. The one-minute scheduler can therefore process at most one object per minute; backlog capacity and scan latency must be measured during approved non-production acceptance before production use. Supabase Cron's HTTP request is queued through pg_net; monitor the pg_net response table and the `evidence_rescan` worker heartbeat rather than treating cron enqueue as scan success.

## Provider and privacy blocker

No cloud malware-scanning provider, cloud scanner endpoint, or scanner credential is currently configured. Emergency evidence may contain personal, medical, or law-enforcement information. Do not submit it to a public multi-tenant scanner (including public sample-sharing services) without an explicit privacy/security approval and suitable contractual terms.

A managed cloud scanner or dedicated container service may incur charges. No resource has been purchased or provisioned. Select an approved provider and authorize any billable resource before provisioning.

## Local development only

Local ClamAV and the existing local worker may remain available for development with synthetic files. They must never be selected by Vercel production or used as the operational path for real organizations.

## Acceptance gates

Do not mark cloud scanning operational until a real non-production cloud integration proves:
- private upload and organization isolation;
- CLEAN sample is promoted only after verified scan;
- EICAR test file is quarantined in a controlled synthetic test;
- malformed, over-size, hash-mismatch, timeout, stale-signature, and provider-auth failures remain blocked;
- duplicate job delivery and expired claim recovery are safe;
- scanner outage alerts reach the configured operator;
- no production evidence is sent to an unapproved external provider.

No cloud scanner has been provisioned or tested. PR #53 remains open and draft; no deployment or merge was performed.


## Cloud scanner HTTP contract

The application adapter expects a private HTTPS service with a bearer token. The base URL is configured only in server-side environment variables.

- GET /health returns JSON with status=ready, signature_version, and signature_updated_at.
- POST /v1/scan accepts the raw file bytes as application/octet-stream with X-RescueIQ-SHA256 and X-RescueIQ-Content-Length headers.
- POST returns JSON with verdict (CLEAN or INFECTED), the same sha256, signature_version, and signature_updated_at.
- Redirects are rejected. The response must be JSON, the verdict must bind to the exact submitted SHA-256, and the signature timestamp must be within the configured freshness window.
- The cloud scanner must independently authenticate the caller, enforce the same size ceiling, scan the exact body bytes, and never return CLEAN when the engine/signatures are unavailable or stale.

This is an integration contract, not a provisioned scanner. Select a privacy-approved provider or authorize a managed container service before configuring credentials. Do not send emergency evidence to a public multi-tenant sample-sharing service without explicit privacy/security approval.
