# RescueIQ — Vercel + Supabase cloud-only architecture

Date: 2026-12-31

## Production runtime boundary

The developer's personal computer is not part of production. No Windows Task Scheduler, local worker, local database, local Redis, local ClamAV, local backup script, or local filesystem path may be required for any production operation.

Local SQLite, Docker, ClamAV, and scripts may remain for development only.

## Existing provider state (read-only inspection)

- Vercel team plan: Hobby.
- Existing Vercel project: rescueiq-command-center, framework Flask, Function region Mumbai (bom1).
- Existing Vercel project is not linked to talhaali404/RescueIQ. The connected Vercel Git integration returned no GitHub namespace/repositories. Do not create a duplicate project. The owner must connect/authorize GitHub and attach the existing project.
- Supabase organization plan: Free.
- Existing Supabase project RescueIQ is ACTIVE_HEALTHY in Mumbai (ap-south-1), with populated application data.
- Existing private Storage bucket rescueiq-organization-evidence exists with a 10 MiB limit.
- Supabase Vault, pg_cron, pg_net, and pgcrypto are installed.
- One existing Supabase Cron job runs the escalation function every 30 seconds; recent executions succeeded.
- No Edge Functions are deployed. No tables are currently published to Supabase Realtime.
- The National Emergency Network schema is not present in the live database. A versioned SQL migration has been prepared in migrations/postgresql/003_national_emergency_network.sql and has not been applied.
- No environment variable values or credentials were decrypted during inspection.

See docs/CLOUD_NATIVE_INFRASTRUCTURE_AUDIT.md for the full audit.

## Target topology

| Layer | Cloud component | Boundary |
|---|---|---|
| Web/API | Existing Vercel Flask project | Stateless request/response Functions only |
| Database | Existing Supabase PostgreSQL | Single application database; shared Transaction Pooler for serverless |
| Evidence | Existing private Supabase Storage bucket | Server-only access; tenant authorization on every request |
| Malware scanning | Approved managed scanner API or isolated cloud scanner container | Async cloud processing; no workstation dependency |
| Scheduler | Supabase Cron (pg_cron) + managed Edge Function/cloud job | Cloud-side schedule, retries, leases, monitoring |
| Backups | Supabase provider backups where entitled + independent cloud destination | Separate failure domain from primary database |
| Encryption | AES-256-GCM envelope encryption + managed KMS/key escrow | Versioned keys and independent recovery |
| Realtime | Supabase Realtime private channels after auth/RLS bridge | Polling/SSE fallback remains until authorization is proven |
| Rate limiting | Shared managed limiter or bounded PostgreSQL-backed atomic limiter | Never per-instance memory in production |
| Monitoring | Vercel + Supabase observability and cloud-job alerts | Verified alert delivery required |

## Vercel configuration

- Keep the existing project and existing Flask framework.
- Preserve Mumbai Function region to align with Supabase Mumbai.
- Repository vercel.json sets a 60-second Function maximum.
- Do not deploy or create a new project as part of configuration review.
- Link the existing project to the GitHub repository only after the owner authorizes/connects the GitHub integration.
- Separate preview and production variables. The existing Vercel inventory contains both scopes, but values were not read; database identity and Transaction Pooler details remain unverified.
- Keep all database, S3-compatible Storage, SMTP, Gemini, and scanner credentials server-side. Never expose Supabase service-role or S3 secret credentials to browser/mobile bundles.

## Supabase database

- Use the existing RescueIQ project only; do not create a second production database.
- Use the exact shared Transaction Pooler URI from Supabase Connect for Vercel, TLS required, prepared statements disabled, and a bounded one-connection pool per warm Function instance.
- Schema changes must be reviewed, additive, version-controlled migrations. Application startup must not run production DDL.
- The current branch now avoids PostgreSQL DDL during Vercel import/startup. SQLite initialization remains for local development.
- Apply the Network migration only to an explicitly designated non-production target first, with a verified backup. The current connected project contains data and is not confirmed as an isolated staging target.

## Evidence and malware scanning

- Keep the existing evidence bucket private.
- S3-compatible Supabase credentials bypass Storage RLS; use them only in Vercel server-side configuration.
- Current code validates file structure, content type, size, and SHA-256. Approval/download remains blocked until scan status is CLEAN.
- Local deferred scanning is prohibited in Vercel/production. It is now rejected by the upload path.
- No cloud malware scanner is configured. Until an approved provider/service is connected, evidence uploads must fail closed.
- A scanner must verify the actual object bytes and signature freshness, then promote only CLEAN objects out of private quarantine.
- Do not send emergency evidence to a public sample-sharing scanner without privacy/security approval and suitable contractual terms.

## Scheduled jobs

- Supabase Cron already runs escalation processing every 30 seconds.
- Supabase Cron can invoke Edge Functions using pg_net; use Supabase Vault for service credentials and review the pg_net queued-request visibility implications.
- No Edge Function is currently deployed. Do not add local worker loops or Windows Task Scheduler for production.
- New scan, backup, retention, and replication jobs must use cloud execution with idempotency, leases, bounded retries, and failure alerts.

## Backups, encryption, and disaster recovery

- The connected Supabase organization is on the Free plan. Do not assume provider-managed automatic backups or PITR are included.
- No independent off-site destination or managed KMS/key escrow is currently provisioned.
- Supabase Vault is installed, but Vault in the primary database alone is not an independent disaster-recovery key escrow.
- Production backup design requires a separately controlled cloud destination, AES-256-GCM envelope encryption, versioned keys, authenticated manifests, retention controls, replication verification, and an isolated restore drill.
- No backup is considered valid merely because a cron schedule or function exists. Record the actual backup artifact, hash, key version, restore result, RPO, and elapsed recovery time.
- Creating a separate backup destination or managed KMS may incur charges and requires explicit owner approval before provisioning.

## Realtime and rate limiting

- The current Realtime publication contains no tables and no Edge Functions are deployed.
- Flask currently uses its own session model. Do not expose private Realtime channels until a secure Supabase Auth/JWT and organization-aware RLS bridge is implemented.
- Existing REST polling/SSE fallback remains authoritative until then.
- The branch now includes a shared PostgreSQL fixed-window storage backend for Flask-Limiter. In production with PostgreSQL, the app selects rescueiq-postgres:// by default; increments use atomic UPSERT and limiter keys are SHA-256 hashed.
- Migration migrations/postgresql/004_rate_limit_storage.sql creates the counter table, service-role-only RLS, and a pg_cron cleanup job. It has not been applied; the backend is source-prepared but not operationally verified.
- RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT=1 in provider settings is ignored unless DEMO_MODE is also enabled. Production must use the shared Postgres backend or explicitly configured shared Redis.

## Plan and production suitability

The observed Vercel Hobby + Supabase Free combination is suitable only for development, demonstration, and controlled staging. It is not an accepted production profile for real emergency organizations: Vercel Hobby is a personal/non-commercial tier; Supabase Free has no automatic database backup/PITR entitlement and may pause inactive projects; cloud scanning, independent backup destination, and KMS are not provisioned. Do not claim an emergency-services SLA or operational readiness on this profile.

No paid resources have been purchased or provisioned. Any plan upgrade, scanner provider, backup destination, KMS, or managed rate-limit service requires explicit approval.

## Current status

- Vercel project exists; GitHub link blocked pending owner authorization.
- Supabase project is active; Network migration is prepared but not applied.
- Private evidence bucket exists; environment-to-bucket match not verified.
- Cloud malware scanner not configured.
- Supabase Free backup entitlement does not include automated backups/PITR.
- Independent cloud backup, KMS, retention, off-site replication, and isolated restore are not provisioned.
- Production shared rate limiting and Realtime authorization bridge are pending.
- No deployment, merge, destructive database operation, or paid resource creation has occurred.
