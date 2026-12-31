# RescueIQ on Vercel Hobby + Supabase (zero-purchase deployment profile)

This is the primary deployment architecture for the current project. It deliberately uses the existing Vercel Hobby account and existing Supabase project; it does not require a VPS, paid Redis, a separate WebSocket host, a paid object-storage account or a paid backup destination.

**Scope:** development, demonstration and controlled staging only. This free-tier design is not approved for real emergency dispatch or a production emergency-services SLA.

## What is already known

- The connected Vercel team reports the Hobby plan.
- The existing Supabase project named RescueIQ is active and is in the Mumbai region (ap-south-1).
- The Vercel team lookup did not show a Git-linked project for this repository. No Vercel project was created or deployed by this work.
- Supabase project inventory shows existing application data. No database tables, records, credentials, Storage buckets or project settings were changed.
- The current Supabase project listing does not expose the subscription tier. This document designs to the Supabase Free quotas; verify the current plan in the dashboard before enabling the profile.
- The current public table inventory did not include the National Emergency Network tables. No schema migration was applied to the existing project. Apply/review the branch's schema before relying on PR #53 endpoints.

## Target architecture

| Capability | Free-tier component | What it means |
|---|---|---|
| Flask web application | Vercel Hobby Python Function | Serverless request/response API; region Mumbai (bom1) |
| Persistent relational data | Existing Supabase Postgres | Use shared Transaction Pooler from Vercel |
| Evidence files | Existing Supabase Storage | Private bucket; server-only S3 credentials |
| Malware scanning | Local ClamAV on the operator's Windows PC | Deferred scan; files remain blocked until local worker confirms CLEAN |
| Background evidence worker | Local Python process on operator PC | Run manually after uploads or while the PC is available |
| Realtime | Existing REST polling fallback | No Redis or separate WebSocket gateway required |
| Rate limiting | Flask-Limiter memory storage | Exhibition-only; per warm function instance, not global |
| Database backup | Local pg_dump via existing backup script | Manual, encrypted local/cloud copy; no automatic Supabase Free backups |
| Monitoring | Vercel and Supabase dashboards + optional GitHub workflow | Basic visibility only; not independent 24/7 incident monitoring |

The Vercel Function region in vercel.json is bom1, which is geographically aligned with the existing Supabase Mumbai region. Keep both in the same region to reduce database latency.

## 1. Vercel configuration

Keep the existing Flask vercel.json entrypoint and Mumbai region. Do not run Docker Compose, clamd, a long-running worker, Redis or Nginx as Vercel services.

Set these Vercel Environment Variables for the intended environment:

- RESCUEIQ_ENV=production
- RESCUEIQ_DEMO_MODE=0
- SECRET_KEY — generate a long random value and keep it only in Vercel secrets.
- RESCUEIQ_DATABASE_URL — Supabase shared Transaction Pooler URI (port 6543), copied from the Supabase Connect panel. Do not construct the pooler hostname manually.
- RESCUEIQ_DB_POOL_MIN_SIZE=1
- RESCUEIQ_DB_POOL_MAX_SIZE=1
- RESCUEIQ_DB_POOL_TIMEOUT_SECONDS=5
- RESCUEIQ_RATE_LIMIT_STORAGE_URI=memory://
- RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT=1
- RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local
- RESCUEIQ_EVIDENCE_STORAGE_PROVIDER=supabase
- RESCUEIQ_EVIDENCE_S3_BUCKET — the private bucket name created in the existing project.
- RESCUEIQ_EVIDENCE_S3_REGION — exact region from Supabase S3 settings.
- RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL — exact HTTPS S3 endpoint from Supabase Storage settings.
- RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID and RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY — server-only credentials from Supabase Storage S3 settings.
- RESCUEIQ_CLAMAV_MAX_SIGNATURE_AGE_SECONDS=604800

Leave RESCUEIQ_CLAMAV_HOST unset in Vercel. Leave RESCUEIQ_REALTIME_REDIS_URL and RESCUEIQ_REALTIME_WS_URL unset. Do not configure a fake public scanner address.

### Database connection behavior

Vercel Functions are short-lived and scale horizontally. Supabase recommends the shared Transaction Pooler for serverless. The application now defaults to one Psycopg connection per warm Vercel instance, requires TLS and disables prepared statements in that environment. Use the exact Transaction Pooler URI copied from the dashboard, including its project-specific username and hostname. The application's database transactions and transaction-scoped advisory locks are compatible with this mode; do not add session-level state, LISTEN/NOTIFY or session advisory locks to request code.

The local Windows evidence worker is a persistent process, so it may use the Supabase Session Pooler URI (port 5432) or a supported direct connection in its own local .env. Do not copy the database password into scripts, source files or browser variables.

### Rate-limit limitation

The existing application explicitly supports ephemeral memory rate limiting on Vercel only when RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT=1 is set. This is a deliberate exhibition exception: counters are per warm function instance and can reset on cold starts or scale-out. It is not a reliable global abuse-prevention control. Keep conservative endpoint limits and do not expose this profile as a production emergency service.

## 2. Evidence storage and upload limits

Create one private Supabase Storage bucket for evidence. Do not enable public access or public custom domains. Keep all object reads/writes behind the Flask server and its organization authorization checks.

Supabase S3 access keys are server-only and bypass Storage RLS with broad Storage access across the project. They are not bucket-scoped credentials. Use them only in Vercel server-side environment variables and the operator's local .env; never place them in JavaScript, HTML, Android resources, GitHub Actions logs or public build variables. Limit access to the Vercel project and the local scanning operator. Rotate the keys if they are exposed.

Vercel Functions have a 4.5 MiB request/response body limit. The application now caps evidence uploads at 3 MiB when VERCEL=1, leaving room for multipart overhead. Local/self-hosted mode retains the 10 MiB cap. For larger files, a future direct-to-Storage signed upload flow is required; do not simply raise the Flask request limit.

### Deferred local malware scanning

Vercel cannot reach a clamd daemon bound to the operator's laptop or a Docker-only private network. A free Supabase Edge Function is not a suitable substitute for ClamAV: it has 256 MiB memory and a 2-second CPU budget on Free, and does not provide a persistent clamd daemon.

The Vercel upload path therefore supports RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local:

1. The app performs its existing extension/signature, PDF/image structure, size and SHA-256 checks.
2. It stores the object in the private pending prefix: private/organization-evidence-pending/{organization_id}/...
3. The database record is created with scan_status=UNKNOWN and scanned_at=NULL.
4. Download and approval routes continue to reject UNKNOWN evidence. The file is not exposed through the application.
5. The operator runs ClamAV locally and starts scripts/run_local_evidence_scan.ps1.
6. The worker fetches the private pending object, verifies stored size/metadata/actual SHA-256, checks ClamAV signature freshness and scans the actual bytes.
7. Only a CLEAN result is copied into the normal private evidence prefix and the database object key is switched. The pending copy is deleted only after the database update commits.
8. INFECTED, malformed, integrity-mismatched or scanner-unavailable evidence remains blocked/quarantined. It is never marked CLEAN on scanner failure.

If the operator PC is offline, evidence remains UNKNOWN and cannot be approved or downloaded. This is safe but not an always-on automated scanning service. Do not use this mode for real emergency-agency evidence or production operations.

### Local Windows scanner setup

Requirements: Docker Desktop/Docker CLI, the existing RescueIQ Python virtual environment with requirements-postgres.txt installed, and a local .env containing the Supabase PostgreSQL and Storage settings.

From the repository root, start the scanner:

    docker compose -f deploy/evidence-worker/docker-compose.vercel-local.yml up -d clamav

Then run:

    .\scripts\run_local_evidence_scan.ps1

The Compose file binds clamd only to 127.0.0.1:3310 and persists FreshClam signatures in a local Docker volume. It does not expose the scanner publicly. The worker uses the local .env and overrides the scanner host to 127.0.0.1. Do not commit .env. If the scanner is unavailable or signatures are stale, the worker exits unsuccessfully and evidence remains UNKNOWN.

## 3. Realtime without Redis or a separate gateway

For the free Vercel/Supabase profile:

- Do not provision Redis or the separate WebSocket gateway.
- Keep RESCUEIQ_REALTIME_WS_URL unset.
- Keep the existing REST polling fallback enabled. Conversations and dispatch lists remain database-authoritative; clients refresh periodically.
- Redis-backed SSE dispatch notifications are optional hints and will not be available without Redis. The portal's bounded REST refresh remains the recovery path.
- Supabase Realtime Broadcast is a possible future managed replacement, but it is not wired into the current Flask session model. Before enabling private channels, implement a verified server-issued Supabase JWT/auth bridge and RLS policies that map the application's custom user IDs and organization memberships. Do not use public channels for emergency organization events and do not expose a Supabase secret/service-role key to the browser.

Supabase Realtime uses WebSockets managed by Supabase, so it can remove the need for a separately hosted gateway after the authorization integration is designed and accepted. This is a future implementation, not a current capability of PR #53.

## 4. Backups with no paid destination

Supabase Free does not include automatic database backups. The existing Restic workflow requires an external repository and is optional only if an already-owned free destination is available; do not buy a backup service for this profile.

For a no-purchase manual process:

1. Install PostgreSQL client tools (pg_dump and pg_restore) on the Windows operator PC.
2. Set the local RESCUEIQ_DATABASE_URL to the Supabase direct connection (preferred for pg_dump) or Session Pooler URI where IPv4 access is required. Do not use Transaction Pooler for pg_dump.
3. Run python scripts/backup_databases.py --output-dir "$HOME/RescueIQBackups".
4. Run python scripts/verify_backups.py against the resulting timestamped folder.
5. Keep at least one encrypted copy on a separate local drive and, if already available, upload the encrypted archive to the user's existing personal cloud drive. Do not upload plaintext SQL dumps or manifests containing sensitive data.
6. Keep the encryption password separately from the backup file. Record the backup timestamp and verify recovery periodically in a new isolated database/directory.

The current backup script creates a checksummed PostgreSQL dump and SQLite side-database copies, but it does not itself encrypt the output. Use an encrypted volume or an independently verified encrypted archive before moving it off-device. No automated off-site copy is claimed until an existing destination and encryption workflow are configured.

## 5. Free-tier resource limits and operational risks

Design against the current published free quotas, and re-check the provider dashboard before enabling the profile:

- Supabase Free: 500 MB database, 1 GB file storage, 5 GB egress and 5 GB cached egress; projects can pause after one week of inactivity.
- Supabase Free does not include automatic database backups or point-in-time recovery.
- Vercel Hobby includes a monthly function invocation allowance and 300-second maximum duration; the current Flask function is configured to 60 seconds.
- Vercel Hobby usage is subject to quotas and usage pauses. Keep file uploads small, limit image/evidence traffic, avoid heavy synchronous jobs and monitor quota consumption.
- Vercel Hobby is intended for personal/non-commercial use. Check the current plan terms before any commercial, agency or operational deployment.

Free-tier quota exhaustion, project pause, function cold starts, rate-limit instance resets, local scanner PC downtime and manual backup cadence are all availability risks. This profile is for a prototype/demo and controlled staging only.

## 6. Provisioning checklist (no purchase)

1. In the existing Supabase project, confirm the project remains active and check its current plan/quotas.
2. Create the private evidence bucket; do not enable public access.
3. Enable S3 protocol in Supabase Storage and generate server-side S3 credentials. Record the exact endpoint and region.
4. Copy the Supabase Transaction Pooler connection string from Connect and configure Vercel environment variables listed above.
5. Configure the Vercel project root to this repository and preserve the existing vercel.json entrypoint. Do not create a second paid project.
6. Set Vercel Hobby region to Mumbai/bom1 (already declared in vercel.json).
7. Keep Redis and WebSocket gateway variables empty; rely on polling.
8. Set RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local.
9. Prepare the Windows local .env and run the local scanner only after the Vercel environment is configured.
10. Apply/review the National Emergency Network schema as a separate, explicitly approved database migration. The existing Supabase project contains application data; never reset, recreate or seed over it.
11. Make a manual verified backup before schema migration and retain it outside the project.
12. Keep PR #53 open and draft until separate acceptance work is authorized and complete.

## 7. What is not provided by this free architecture

- Always-on malware scanning when the operator PC is off.
- A globally shared rate limiter across Vercel instances.
- Push-style real-time dispatch or a dedicated WebSocket gateway.
- Automatic daily Supabase database backups or point-in-time recovery.
- Guaranteed 24/7 external monitoring, support, uptime SLA or emergency dispatch availability.
- Android fleet operations, physical-device acceptance, agency identity validation or legal operating agreements.

These are explicit capability gaps, not reasons to silently add paid infrastructure. Upgrade only if the project owner later chooses to fund those requirements.
