# RescueIQ Backup Automation — Vercel + Supabase Platform Boundary

**Decision date:** 2026-12-31  
**Scope:** Existing Vercel Hobby project and existing Supabase Free RescueIQ project only. No paid service, third-party cloud account, new project, or deployment is authorized.

## Executive finding

The current repository contains two distinct backup implementations:

1. The local backup scripts implement workstation/operator-driven backup and AES-256-GCM protection. They are not cloud automation and must not be treated as production recovery.
2. The deploy/cloud-backup directory implements a substantial Cloud Run/GCS/KMS job, including PostgreSQL 17 pg_dump, encrypted publication, read-back verification, valid markers, restore, retention and replication. It is a Google Cloud architecture, not a Vercel/Supabase-only architecture. It requires Cloud Run, Artifact Registry, Cloud Scheduler, GCS, KMS, Secret Manager and separate IAM identities. Those services are not provisioned and are outside the current account/plan constraint.

Neither implementation is currently an operational cloud backup.

## Verified platform facts

- The connected Supabase RescueIQ project is gacxujtqebnqhdrrmorm, region ap-south-1, PostgreSQL 17, and ACTIVE_HEALTHY.
- The connected organization plan is Free (confirmed in the existing provider audit).
- Supabase Free does not provide automatic daily database backups or downloadable provider backups. Supabase recommends manual supabase db dump exports; automatic daily backups begin on Pro. See [Supabase Free-plan backup policy](https://supabase.com/kb/faqs/platform/free-plan-backups) and [Database Backups](https://supabase.com/docs/guides/platform/backups).
- The existing Vercel project is Hobby. Its scheduled functions can run at most once per day, with invocation time only guaranteed within the scheduled UTC hour. A schedule only invokes a function; it does not supply pg_dump, a durable job runner, an independent backup destination, or a key-management service. See [Vercel Cron usage and pricing](https://vercel.com/docs/cron-jobs/usage-and-pricing).
- Vercel's project currently has separate Preview and Production RESCUEIQ_DATABASE_URL entries and separate per-environment S3 key entries. Values were not decrypted. Storage bucket, endpoint, region and provider configuration are shared across Development, Preview and Production. No backup-specific environment variables are present.
- The existing private Supabase evidence bucket is in the same Supabase project/failure domain as the source database. It is not an independent off-site backup destination.
- No Supabase Edge Functions are deployed. No dedicated non-production restore project/database has been approved. An inactive second Supabase project exists in the account, but it is not identified as a RescueIQ recovery target and must not be repurposed without explicit designation.
- The existing Vercel project rescueiq-command-center exists, but the current Git association is unresolved. The latest deployment metadata references the feature branch, while the connected team Git-link lookup returned no linked repository. Do not attempt relinking if it could create a duplicate project or trigger a deployment.

## Why a Vercel/Supabase-only daily job is not yet safe to implement

A Vercel Schedule can trigger a route once daily on Hobby, but a safe full PostgreSQL backup requires a supported, bounded export mechanism that covers schema, data, sequences, constraints, indexes, functions, extensions, ownership/privileges and a consistent snapshot. The current Vercel Flask function is not provisioned with the PostgreSQL pg_dump client, and a normal Vercel function is not a durable long-running job environment. A hand-written table-by-table SQL exporter would not be equivalent to a verified PostgreSQL dump and could silently omit database objects or create inconsistent snapshots.

A private bucket in the same Supabase project does not meet the independent off-site requirement. A second independent destination and independent recovery-key custody are mandatory for disaster recovery, not optional implementation details. The existing GCP solution addresses these concerns but is outside the approved Vercel/Supabase-only footprint and requires billable infrastructure.

Therefore, do not add a cron route that reports success after exporting only a subset of tables, do not label same-project Storage as off-site, and do not enable a schedule that cannot produce a complete recoverable backup.

## Safe work completed in this increment

- Re-inspected PR #53 and confirmed it remains OPEN, DRAFT, UNMERGED.
- Re-inspected the live RescueIQ Supabase project state and confirmed it is ACTIVE_HEALTHY; no database writes were made.
- Reconfirmed there are no deployed Supabase Edge Functions.
- Re-inspected the Vercel project and environment-variable inventory without decrypting secret values.
- Confirmed no backup-specific Vercel environment variables exist.
- Reviewed the existing Cloud Run backup job, scheduler templates, local backup orchestrator, encryption envelope and inventory/retention implementation.
- Recorded the platform incompatibility and explicit acceptance blockers instead of introducing an incomplete exporter.

## Required owner decision / external dependency

To complete automated independent cloud backups, one of these must be explicitly approved:

1. **Remain Vercel + Supabase Free only:** accept that fully automated independent database backups cannot be delivered on the current supported platform footprint; retain manual operator exports as a temporary non-production safeguard, and do not claim DR acceptance.
2. **Use Supabase Pro or above:** enables provider-managed daily database backups, but does not by itself provide independently controlled AES-256-GCM encrypted exports, separate evidence-object replication, or an isolated restore drill.
3. **Authorize a separate managed backup execution/destination/KMS stack:** the existing Cloud Run/GCS/KMS implementation can be provisioned only after the owner explicitly approves the external provider, project, ongoing costs, destination, key custody and restore target.

No option has been selected in this increment. No paid resources, projects, buckets, keys, schedules, credentials, migrations or deployments were created or changed.

## Acceptance status

| Requirement | Status |
|---|---|
| Complete automated cloud database export | BLOCKED — no approved compatible execution path |
| AES-256-GCM cloud backup | IMPLEMENTED IN GCP TEMPLATE ONLY; not operational |
| Managed key wrapping/rotation | GCP KMS template only; no key provisioned |
| Atomic cloud publication and verification | Implemented in GCP source; not operationally verified |
| Cloud retention | GCP template only; not operational |
| Independent off-site replication | BLOCKED — no approved independent destination |
| Isolated restore | GCP restore source exists; no isolated target or drill |
| Genuine encrypted backup artifact | NOT CREATED |
| Recovery duration/RPO/RTO evidence | NOT MEASURED |
| Phase 1 | NOT COMPLETE |
