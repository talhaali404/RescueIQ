# RescueIQ evidence malware scanning — cloud-only production boundary

## Production rule

Production evidence scanning must run entirely in approved cloud infrastructure. The developer's PC, Windows Task Scheduler, local Docker, local ClamAV, and local Python workers are not production dependencies.

The existing rescan_organization_evidence.py, evidence_worker_loop.py, and Docker Compose files are local-development/self-hosting artifacts only. Do not configure Vercel production to use deferred_local.

## Current implementation state

- Vercel uploads are limited to 3 MiB to remain under the Function request-body limit.
- Evidence objects use a private Supabase Storage bucket; the connected Supabase project currently has a private bucket named rescueiq-organization-evidence.
- The application validates PDF/JPEG/PNG signatures, structure, size, and SHA-256 before storage.
- The scan lifecycle supports UNKNOWN, CLEAN, and QUARANTINED states, claim leases, integrity checks, and fail-closed approval/download behavior.
- The current scanner implementation speaks the ClamAV daemon protocol over TCP. No cloud scanner endpoint/provider is configured.
- deferred_local is now rejected in Vercel and production. The default inline mode also fails closed when no scanner is reachable.
- No cloud scanner Edge Function or dedicated cloud scanner service is deployed.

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
