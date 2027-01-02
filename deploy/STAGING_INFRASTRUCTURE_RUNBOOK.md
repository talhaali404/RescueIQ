# RescueIQ cloud-only staging and operational acceptance runbook

Date: 2026-12-31
PR: #53 — keep open and draft; do not merge or deploy.

## Mandatory runtime boundary

Production and staging must not depend on the developer's PC. Do not use Windows Task Scheduler, local background workers, local databases, local Redis, local ClamAV, local backup scripts, or developer filesystem paths for cloud operations. Local tools may be used only for development with synthetic data.

## Existing project safety

- Existing Vercel project: rescueiq-command-center, Flask, Mumbai Function region.
- Existing Vercel project is not linked to the GitHub repository. The connected Vercel integration returned no GitHub namespace/repositories. Owner action is required to authorize GitHub and attach the existing project; do not create a duplicate.
- Existing Supabase RescueIQ project: ACTIVE_HEALTHY, Free plan, Mumbai region, populated application database.
- Existing database contains application records. No reset, overwrite, seed, destructive SQL, or migration was performed.
- Existing private evidence bucket rescueiq-organization-evidence exists (10 MiB configured limit).
- Existing Supabase Cron escalation job is active and recent runs succeeded.
- No Edge Functions are deployed, no Realtime tables are published, and the Network tables are absent from the current live database.

## Gate 1 — Vercel and GitHub

1. Owner connects/authorizes GitHub in Vercel.
2. Attach the existing rescueiq-command-center project to talhaali404/RescueIQ without creating another project.
3. Confirm the production branch and feature preview behavior.
4. Confirm Flask framework, project root, build/output settings, Mumbai Function region, and 60-second Function limit.
5. Separate preview and production environment variables and verify the exact database identity for each without printing credentials.
6. Do not create a deployment during this phase.

## Gate 2 — Supabase connection and schema

1. Confirm the exact shared Transaction Pooler URI and TLS configuration for Vercel.
2. Confirm preview and production are isolated as intended; the existing populated project must not be treated as staging without explicit designation.
3. Review migrations/postgresql/003_national_emergency_network.sql against the current schema.
4. Provision an isolated non-production target only after the owner confirms any associated cost.
5. Take and verify a pre-migration backup, apply the additive migration to staging, inspect foreign keys/indexes/RLS, and record evidence.
6. Only after staging acceptance and explicit release authorization may the migration be considered for production.
7. Never let Vercel application startup run DDL; PostgreSQL schema changes are migration-managed.

## Gate 3 — Private evidence storage and cloud malware scanning

1. Verify that the Vercel server-side Supabase Storage endpoint, region, existing private bucket, and S3-compatible credentials refer to the approved existing project. Do not decrypt or print secrets in logs.
2. Keep the bucket private; do not enable public access.
3. Do not provision a scanner from another cloud provider or introduce a paid service. The current Vercel + Supabase-only scope has no approved production malware scanner.
4. Keep evidence scan state UNKNOWN and fail closed until an in-boundary scanner capability is explicitly approved and implemented. Do not approve or download unscanned evidence.
5. Verify organization isolation for upload, review, download, and deletion only in an approved non-production environment.
6. Record scanner availability as an external acceptance blocker, not as a completed capability. Local ClamAV and deferred_local are development-only and are not production options.

## Gate 4 — Cloud scheduled jobs

- Use Supabase Cron/pg_cron and managed Edge Functions or an approved cloud job runner.
- The existing escalation cron job is already active; preserve it and verify its recorded run history.
- Add scan processing, backup, retention, and replication schedules only after their cloud functions/services exist.
- Every job needs idempotency, claim leases, bounded retries, concurrency limits, and failure alerts.
- No local process or Windows scheduler may be required.

## Gate 5 — Backups, encryption, replication, restore

1. Supabase organization is currently Free; do not assume automatic database backups or PITR.
2. Select an independent cloud backup destination separate from the primary Supabase project.
3. Use AES-256-GCM envelope encryption, unique nonce per backup, versioned keys, and managed KMS or separately protected key escrow.
4. Publish only complete authenticated backups; record manifests, hashes, key version, and coverage.
5. Implement cloud retention and replication checks without deleting the last known-good recoverable backup.
6. Restore an encrypted backup into a separate non-production Supabase project or isolated PostgreSQL database.
7. Verify schema, record counts, relationships, and constraints; record actual recovery duration and RPO.
8. No destination/KMS is currently provisioned. Any billable resource requires explicit approval.

## Gate 6 — RLS, Realtime, rate limiting, monitoring

- Keep RLS enabled on sensitive tables and verify least-privilege policies with real authenticated test identities.
- Do not publish sensitive tables or use public Realtime channels as a shortcut.
- Implement a secure Supabase Auth/JWT bridge from the existing Flask session model before private Realtime subscriptions.
- Replace production memory:// rate limiting with a shared managed limiter or a bounded atomic PostgreSQL limiter.
- Configure Vercel/Supabase and cloud-job/scanner/backup alerts; verify actual delivery to approved recipients.
- Remediate the current mutable search_path advisor warning through a reviewed migration and re-run advisors in staging.

## Gate 7 — Final Phase 1 acceptance

- The native Android application, Android build pipeline, and Android-specific documentation were removed from Phase 1 scope. Do not recreate them as an acceptance requirement. Platform-neutral server device and telemetry APIs remain part of the Network backend.
- Complete browser and integration acceptance in an approved non-production environment after the required Vercel/Supabase configuration and migration approvals are available.
- Verify organization isolation, dispatch lifecycle, unit telemetry, conversations, evidence authorization, scanner fail-closed behavior, and provider outage handling.
- Record actual results and remaining external blockers. Do not claim real-agency authorization, production readiness, or emergency-service SLA without evidence.

## Current blockers and status

| Item | Status |
|---|---|
| Vercel project exists | Confirmed |
| GitHub link to existing Vercel project | Owner authorization required |
| Supabase project active | Confirmed |
| Supabase plan | Free |
| Private evidence bucket | Exists; Vercel variable mapping not verified |
| Network migration | Prepared in branch; not applied |
| Cloud malware scanner | Not configured |
| Supabase automatic backup/PITR | Not included on observed Free plan |
| Independent backup destination/KMS | Not provisioned |
| Isolated restore drill | Not performed |
| Production global rate limiting | Not configured |
| Realtime JWT/RLS bridge | Not implemented |
| Monitoring/alert delivery | Not verified |
| Android app | Removed from Phase 1 scope |

No tests, builds, lint, security scans, migration execution, cloud provisioning, deployment, or merge was performed while preparing this runbook. PR #53 remains open and draft.
