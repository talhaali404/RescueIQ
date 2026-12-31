# RescueIQ Infrastructure Readiness — Vercel + Supabase Free Tier

Repository: talhaali404/RescueIQ  
PR: #53 — feature/national-emergency-network (keep open/draft; no merge/deploy)

**Deployment constraint:** no paid hosting, subscriptions, Redis, VPS, dedicated gateway or paid storage/backup destination. This tracker supersedes the earlier generic self-hosted staging plan and targets the existing Vercel Hobby team and existing Supabase RescueIQ project.

## Status definitions

- **NOT STARTED** — no meaningful preparation exists.
- **CONFIGURATION PREPARED** — repository-side configuration exists; provider settings/operator action remain.
- **READY FOR PROVISIONING** — exact free-tier setup inputs and steps are documented.
- **PROVISIONED** — external service exists and is configured, but acceptance evidence is incomplete.
- **OPERATIONALLY VERIFIED** — staging acceptance evidence is recorded.
- **BLOCKED** — cannot proceed without a named dependency, credential, approval or environment.

## Observed account/project context

| Item | Observed state |
|---|---|
| Vercel team | Hobby plan |
| Vercel Git project | No linked project for this repository appeared in the connected team lookup |
| Supabase project | Existing RescueIQ project, ACTIVE_HEALTHY |
| Supabase region | ap-south-1 (Mumbai) |
| Supabase subscription tier | Not exposed by project listing; plan against Free quotas until dashboard confirms |
| Supabase Edge Functions | No Edge Functions listed in the existing project |
| Existing database | Populated application tables/data are present; no data was changed |
| National Emergency Network schema | Not present in the public table inventory at inspection time; no migration applied |

No Vercel project, Supabase project, bucket, credential, DNS record or paid resource was created.

## Readiness matrix

| Component | State | Current preparation/evidence | Outstanding action |
|---|---|---|---|
| Vercel Hobby Flask runtime | CONFIGURATION PREPARED | Existing vercel.json, Mumbai bom1, serverless pool defaults | Link/confirm existing Git project and set Vercel environment variables |
| Supabase PostgreSQL | PROVISIONED | Existing RescueIQ project active in Mumbai; app tables/data exist | Confirm Free plan/quotas; configure Transaction Pooler URI in Vercel; separately apply reviewed Network schema |
| Supabase private evidence Storage | READY FOR PROVISIONING | Existing S3-compatible storage integration; private-only application access; deferred pending prefix; integrity checks; setup guide | Create private bucket in existing project, enable S3 protocol, set server-only credentials and verify |
| ClamAV local deferred scanner | CONFIGURATION PREPARED | deploy/evidence-worker/docker-compose.vercel-local.yml; scripts/run_local_evidence_scan.ps1; upload UNKNOWN state; pending-to-clean promotion worker | Docker Desktop/local PC, local .env, private bucket and scanner acceptance |
| Redis | NOT REQUIRED for free profile | REST polling remains authoritative; Redis integration remains optional | Do not provision. Consider only if a free managed endpoint already exists and is approved |
| Separate WebSocket gateway | NOT REQUIRED for free profile | WebSocket URL remains unset; REST polling fallback retained | Do not provision. Future Supabase Realtime requires secure auth/JWT/RLS integration |
| Rate limiting | CONFIGURATION PREPARED with limitation | Existing explicit Vercel memory:// exception | Set RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT=1 for exhibition only; per-instance counters are not global |
| Database backup | CONFIGURATION PREPARED | scripts/backup_databases.py, scripts/verify_backups.py, isolated restore tooling | Windows pg_dump/pg_restore and manual encrypted copy to an existing drive/cloud destination |
| Off-site Restic replication | BLOCKED / OPTIONAL | Existing Restic replication and repository check scripts remain | Requires an already-owned remote repository and Restic; no paid destination will be created |
| Monitoring | CONFIGURATION PREPARED / LIMITED | Vercel and Supabase dashboards; application health endpoints | No independent 24/7 monitor/alert service in the no-purchase profile |
| Operational verification | BLOCKED | Acceptance checklist documented | Staging environment configuration and safe synthetic evidence required |
| Final production acceptance | NOT STARTED | Scope documented | Full acceptance, security/reliability testing, Android device acceptance, agency/legal sign-off and separate release approval |

## 1. Vercel Hobby runtime

### Files
- vercel.json — existing Flask Python Function, Mumbai region (bom1), 60-second configured duration.
- app.py — Vercel database pool defaults to one connection, TLS required, prepared statements disabled.
- organization_network.py — Vercel evidence request size capped at 3 MiB.

### Environment variables
- RESCUEIQ_ENV=production
- RESCUEIQ_DEMO_MODE=0
- SECRET_KEY — server-side secret
- RESCUEIQ_DATABASE_URL — Supabase shared Transaction Pooler URI (port 6543), exact URI from Supabase Connect panel
- RESCUEIQ_DB_POOL_MIN_SIZE=1
- RESCUEIQ_DB_POOL_MAX_SIZE=1
- RESCUEIQ_DB_POOL_TIMEOUT_SECONDS=5
- RESCUEIQ_RATE_LIMIT_STORAGE_URI=memory://
- RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT=1 (exhibition-only; not globally shared)
- RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local
- Supabase Storage variables listed below

Vercel Hobby is intended for personal/non-commercial use. Quotas and function limits apply. Do not claim emergency-services SLA or production readiness.

## 2. Supabase PostgreSQL

Existing project is active in Mumbai. Vercel must use Supabase shared Transaction Pooler, not a direct connection. Transaction pooler does not support prepared statements; the Vercel Psycopg configuration disables them. Use TLS and a single connection per warm function instance.

Local backup commands should use direct PostgreSQL connection or the shared Session Pooler (port 5432), not the Transaction Pooler.

The inspected public table inventory did not show National Emergency Network tables. No migration was applied because the project already contains application data. Review the schema and take a verified backup before any separate migration. Never reset or recreate this project.

## 3. Private Supabase evidence Storage

### Required environment variables
- RESCUEIQ_EVIDENCE_STORAGE_PROVIDER=supabase
- RESCUEIQ_EVIDENCE_S3_BUCKET
- RESCUEIQ_EVIDENCE_S3_REGION
- RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL
- RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID
- RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY

Create a private bucket in the existing project; no new project is required. Keep all objects private and use only server-side credentials. Supabase S3 access keys bypass Storage RLS and grant broad project Storage access; they are not bucket-scoped. Never expose them in browser/mobile code or public build variables.

Vercel request bodies are limited to 4.5 MiB; the app caps uploads at 3 MiB in Vercel mode. Larger uploads require a future direct-to-Storage signed-upload design.

## 4. ClamAV local deferred scanning

### Files
- deploy/evidence-worker/docker-compose.vercel-local.yml
- deploy/evidence-worker/README.md
- scripts/run_local_evidence_scan.ps1
- scripts/rescan_organization_evidence.py
- organization_network.py

### Vercel mode
- RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local
- RESCUEIQ_CLAMAV_HOST unset in Vercel.
- Upload objects are written to the private pending prefix and database scan_status remains UNKNOWN.
- Download and approval endpoints reject UNKNOWN.
- Local worker checks actual bytes and SHA-256, verifies ClamAV signature freshness and scans using clamd.
- Only CLEAN results are promoted into the normal private evidence prefix and switched to CLEAN in the database.
- Infected, corrupt, malformed, stale-signature or unavailable-scanner cases remain blocked/quarantined.

### Local scanner environment
- Docker Desktop/Docker CLI on the Windows operator PC.
- Local .env with RESCUEIQ_ENV=development, RESCUEIQ_DEMO_MODE=0, Supabase DB and Storage settings.
- RESCUEIQ_CLAMAV_HOST=127.0.0.1
- RESCUEIQ_CLAMAV_PORT=3310
- RESCUEIQ_CLAMAV_TIMEOUT=30
- RESCUEIQ_CLAMAV_MAX_SIGNATURE_AGE_SECONDS=604800

Start with docker compose -f deploy/evidence-worker/docker-compose.vercel-local.yml up -d clamav and run scripts/run_local_evidence_scan.ps1. The scanner binds to loopback only. If the PC is off, evidence stays UNKNOWN and unavailable. This is not always-on malware protection and is not suitable for real emergency evidence.

The original full private-host Docker stack remains an optional self-hosted alternative, not part of the no-purchase deployment.

## 5. Realtime without Redis/gateway

- Keep RESCUEIQ_REALTIME_REDIS_URL unset.
- Keep RESCUEIQ_REALTIME_WS_URL unset.
- Do not provision Redis or the separate WebSocket gateway.
- Existing REST polling is the authoritative recovery path.
- Supabase Realtime Broadcast may be integrated later, but the current Flask app uses custom cookie sessions rather than Supabase Auth. Private Realtime channels require a reviewed JWT bridge and RLS policies that map app users and organization memberships. Do not use public emergency channels or browser service-role keys.

## 6. Backups without paid storage

Supabase Free does not include automatic database backups or PITR. Existing backup tooling creates checksummed pg_dump/SQLite backup sets but does not itself encrypt them.

No-purchase manual process:
1. Install pg_dump and pg_restore on Windows.
2. Use direct DB or Supabase Session Pooler URI for pg_dump.
3. Run scripts/backup_databases.py to an external local folder.
4. Run scripts/verify_backups.py.
5. Encrypt the output using an encrypted drive or independently verified encrypted archive.
6. Keep a copy on a separate drive and, if already available, an existing personal cloud drive. Do not upload plaintext DB dumps.
7. Periodically verify recovery in a new isolated database/directory.

Restic replication remains optional only if the user already has an approved remote repository and Restic. No new paid repository will be provisioned.

## 7. Free-tier constraints

Plan against the published Supabase Free limits until the dashboard confirms the current subscription:
- 500 MB Postgres database
- 1 GB file storage
- 5 GB egress and 5 GB cached egress
- Free projects may pause after one week of inactivity
- No automatic daily database backups or PITR

Vercel Hobby includes 300-second maximum Function duration; the app currently sets 60 seconds. The function body limit is 4.5 MiB. Hobby usage is quota-limited and subject to personal/non-commercial plan terms.

The no-purchase profile has known risks: manual malware worker downtime, per-instance rate limits, polling latency, manual backups, no independent 24/7 monitor and no uptime SLA.

## 8. Operational verification plan (not executed)

1. Vercel: preview deployment, environment variables, serverless function and pooler connectivity.
2. Supabase: private bucket policy, credentials, object upload/download through server, quotas and project status.
3. Evidence: pending UNKNOWN upload, local CLEAN promotion, EICAR quarantine, integrity mismatch, stale signatures and scanner outage fail-closed behavior.
4. Authorization: cross-organization evidence access denied; approval/download remain blocked before CLEAN.
5. Realtime: polling recovers message/dispatch changes without Redis.
6. Backup: pg_dump archive integrity, manifest checksums and isolated restore.
7. Record timestamps, redacted output, software versions and operator identity.

No acceptance tests were run. Do not mark OPERATIONALLY VERIFIED without evidence.

## 9. Final production acceptance

NOT STARTED. Requires a funded/approved always-on malware scanning design, global rate limiting, secure private realtime, automated off-site backups, independent monitoring, full tests/security/performance work, Android physical-device acceptance, agency identity/legal approvals and a separate production release decision.

## Current execution boundary

This is repository-side preparation for the existing Vercel/Supabase stack. No new project, bucket, secret, deployment, migration, backup, DNS or paid resource was created. No tests/builds/lint/QA/runtime checks were run. PR #53 remains open and draft, unmerged and undeployed.
