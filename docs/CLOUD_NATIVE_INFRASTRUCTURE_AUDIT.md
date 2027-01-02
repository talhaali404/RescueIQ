# RescueIQ Cloud-Native Infrastructure Audit

Date: 2026-12-31
Repository: `talhaali404/RescueIQ`
PR: #53 — `feature/national-emergency-network`
Status: Read-only provider inspection; no deployment, merge, migration, credential read, or resource creation performed.

## Non-negotiable runtime boundary

Production must not depend on the developer's PC, Windows Task Scheduler, local background processes, local database files, local Redis, or local evidence storage. Local tools may remain for development only. All production jobs must execute on managed cloud infrastructure.

## Vercel inspection

- Existing team: Hobby plan.
- Existing project: `rescueiq-command-center`; do not create a duplicate.
- Framework: Flask.
- Default Function region: `bom1` (Mumbai).
- Project-level default Function timeout: 300 seconds; repository `vercel.json` sets the Flask Function maximum to 60 seconds.
- Existing project domains are attached. No domain or DNS change was made.
- The project has a READY latest deployment, but the project is not linked to `talhaali404/RescueIQ`; Vercel's Git deployment context reports no linked projects. GitHub namespace discovery and repository search through the connected Vercel account returned no GitHub namespaces/repositories.
- The current Vercel integration exposes no supported action to attach this existing unlinked project to GitHub. Do not create a second project. Blocker: the owner must connect/authorize the GitHub integration in Vercel and attach this existing project to `talhaali404/RescueIQ`.
- No preview deployment exists for `feature/national-emergency-network` because there is no repository link.

### Environment variable inventory (names/scopes only; values were not read)

- Existing production/preview configuration includes `RESCUEIQ_DATABASE_URL`, `SECRET_KEY`, `RESCUEIQ_ENV`, `RESCUEIQ_DEMO_MODE`, `CRON_SECRET`, `RESCUEIQ_CRON_SECRET`, SMTP settings, Gemini, admin bootstrap settings, and evidence S3-compatible storage settings.
- Evidence storage key/endpoint/bucket/region variables exist across environments, but their values were not decrypted; the configured bucket/endpoint/region cannot yet be matched to the existing Supabase bucket.
- `RESCUEIQ_EVIDENCE_SCAN_MODE` is not present in the inventory. The code defaults to inline scanning, which fails closed if the scanner is unavailable; there is no cloud scanner integration configured.
- `RESCUEIQ_RATE_LIMIT_STORAGE_URI` is not present. `RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT=1` is configured for production and preview. This is per-instance memory limiting and is not acceptable for real production emergency operations.
- Database URL values were not read, so the exact pooler hostname, TLS settings, database identity, and preview/production separation remain unverified.
- Do not print, decrypt, rotate, or replace secrets during inspection.

## Supabase inspection

- Existing project `RescueIQ` is `ACTIVE_HEALTHY`, region `ap-south-1` (Mumbai), PostgreSQL 17.12.
- Existing database is populated. No rows, schema, settings, credentials, or buckets were modified.
- Migration history contains 9 applied migrations.
- Public application tables are present and RLS is enabled on the inspected tables.
- Existing RLS policies found in the public schema grant backend `service_role` access. No organization/network tables were found in the live public schema.
- Existing private Storage bucket `rescueiq-organization-evidence` exists with a configured 10 MiB limit. Its bucket is not public. Storage access is performed by server-side S3-compatible credentials; those credentials bypass Storage RLS and must remain server-only. Bucket/environment-variable correspondence has not been verified.
- `pg_cron`, `pg_net`, `pgcrypto`, and Supabase Vault are installed.
- An existing active Supabase Cron job invokes `public.rescueiq_process_escalations()` every 30 seconds. The five most recent recorded runs succeeded. This is actual provider-side scheduled execution.
- No Supabase Edge Functions are deployed.
- The `supabase_realtime` publication currently contains no tables.
- Supabase Security Advisor reports a mutable `search_path` warning for `public.rescueiq_process_escalations()`. This must be fixed in a reviewed versioned migration and then rechecked; do not patch the live function outside the approved migration workflow.
- Performance Advisor reports two unused-index informational findings; do not drop indexes without workload evidence.

## Repository source findings

- `vercel.json` already declares the Flask framework, Mumbai region, and a 60-second Function limit.
- `app.py` supports PostgreSQL through `RESCUEIQ_DATABASE_URL`, with one connection per warm Vercel instance and TLS/prepared-statement handling for Vercel. It retains SQLite for local development.
- National Emergency Network tables are currently created by `init_organization_schema()` at application initialization using runtime DDL. The live Supabase database has none of these tables. This must be converted into reviewed, version-controlled PostgreSQL migration(s), with production startup no longer attempting schema mutation.
- The repository currently has only two files under `migrations/postgresql/`; they describe the primary schema and escalation function, not the full National Emergency Network schema.
- Existing evidence scanning supports inline ClamAV and `deferred_local`. The latter requires a developer/operator PC and is prohibited for production. There is no cloud malware scanner provider configured.
- Existing backup scripts are host/filesystem-oriented and require local paths/key files; they are not a cloud backup service.
- Existing long-running worker scripts, Docker Compose stacks, systemd units, and Windows scripts may remain as local development/self-hosting artifacts only. They must not be a production dependency.

## Cloud-native target design

1. **Vercel**: Flask request/response runtime only; existing project, linked to the GitHub repository after owner authorization; separate preview and production settings; no deploy during this phase.
2. **Supabase PostgreSQL**: the one existing application database; formal additive migrations; preserve current data; runtime DB access through the shared Transaction Pooler and bounded connection pool.
3. **Supabase Storage**: retain the existing private evidence bucket; server-only access; tenant/organization authorization before every operation; short-lived signed downloads only after CLEAN scan status.
4. **Malware scanning**: private quarantine upload, managed cloud scanner endpoint or isolated cloud scanning service, asynchronous job/queue, idempotent scan claims, signature freshness, retries, audit history, and fail-closed promotion. A privacy-approved provider and credentials are not currently available; do not upload emergency evidence to a public multi-tenant scanning service without explicit privacy/security approval.
5. **Scheduled jobs**: use Supabase Cron/pg_cron and managed Edge Functions or another approved cloud job runner. Supabase docs support pg_cron invoking Edge Functions via pg_net; store service credentials in Vault, and account for pg_net's queued-request visibility caveat. Do not introduce local schedulers/workers.
6. **Backups**: first verify the Supabase subscription and provider backup entitlement. If provider backups do not meet recovery objectives, use an independent managed backup/export destination. No independent destination or KMS is currently provisioned.
7. **Encryption/key custody**: AES-256-GCM envelope encryption with unique nonce, versioned keys, authenticated manifests, and recovery-tested key retrieval. Supabase Vault is installed but is not an independent disaster-recovery key escrow by itself. A separately controlled managed KMS or protected key escrow is required for independent recovery.
8. **Retention/replication**: cloud scheduled job, integrity-aware deletion, last-known-good protection, separate destination credentials, and independently verified replica checks.
9. **Rate limiting**: replace per-instance memory counters with a shared managed limiter or a carefully bounded PostgreSQL-backed atomic limiter. No shared limiter endpoint is configured.
10. **Realtime**: keep REST polling/SSE fallback until a secure Supabase Auth/JWT and RLS authorization bridge is implemented. Do not publish sensitive tables or enable public channels as a shortcut.
11. **Monitoring**: Vercel/Supabase observability plus cloud job/scanner/backup failure alerts with verified destinations.

## Evidence rescan scheduler source update — 2026-12-31

The branch now contains a cloud-only scheduling path for evidence rescans:

- The Flask Function exposes a dedicated-secret-protected `POST /api/cron/evidence-rescan` endpoint. It handles no more than one due evidence record per invocation and uses the existing claim-fenced storage-integrity and malware-scan implementation.
- `vercel.json` includes the `scripts/**` package so the rescan function can import the existing worker logic in the Vercel bundle.
- Migration 007 schedules the endpoint every minute through the already-installed Supabase Cron/pg_net/Vault extensions. It resolves the endpoint URL and request secret from Vault at execution time rather than embedding secret material in SQL or the cron command.
- Required Vault names are `rescueiq_evidence_cron_url` and `rescueiq_evidence_cron_secret`; Vercel requires `RESCUEIQ_EVIDENCE_CRON_SECRET` and optionally `RESCUEIQ_EVIDENCE_RESCAN_STALE_DAYS`.

This is source implementation only. Migration 007 is not applied; Vault values and Vercel variables are not provisioned; the Vercel endpoint is not deployed; no scan has been executed through this path. A privacy-approved cloud scanner endpoint and credentials remain prerequisites. A queued pg_net request is not proof of a successful scan; acceptance must inspect HTTP responses, scan-state transitions, audit records and the evidence-rescan heartbeat. The endpoint's one-object-per-minute throughput has not been load- or latency-tested.

## SLA scheduler source update — 2026-12-31

The Python escalation workflow includes both critical-incident escalation and configured review/response SLA notifications. Migration 008 now prepares a Supabase Cron/pg_net call to the existing authenticated Vercel `/api/cron/escalations` endpoint once per minute. The endpoint already runs `process_escalations()` and records its heartbeat; database-side critical escalation remains idempotent and the existing provider-side database function schedule is not replaced.

The schedule reads `rescueiq_escalation_cron_url` and `rescueiq_escalation_cron_secret` from Supabase Vault at execution time. The secret must match Vercel's `RESCUEIQ_CRON_SECRET` (or the documented fallback `CRON_SECRET`). Migration 008 is source-prepared only. It has not been applied; no Vault entries, Vercel variables, schedules, deployment or live data were changed. No SLA notification delivery or timing has been verified.

## Current blockers

- Owner action: connect the existing Vercel project to the GitHub repository; current connected Vercel Git integration exposes no GitHub namespace/repository.
- Provider action/confirmation: verify Supabase plan, quotas, backup entitlement, and project recovery options.
- Secret configuration: confirm environment values/scopes without exposing them; ensure preview and production use the intended separate databases/projects before migration.
- Privacy/provider decision: approve a cloud malware-scanning provider or cloud runtime and provide authorized credentials.
- Independent backup destination and managed KMS/key escrow are not configured.
- Network migration is not present in the live database and must be generated/reviewed from the branch's schema before application.
- Realtime authorization is not integrated; no tables are published.
- Production global rate limiting and independent monitoring/alerts are not configured.

## Change and safety log

- Inspection used read-only Vercel project/environment metadata, Supabase project/table/migration/extension/cron/advisor queries, and GitHub branch files.
- Environment variable values and credentials were not decrypted or printed.
- No Vercel or Supabase resources were created, modified, paused, deleted, or deployed.
- No database migration was applied; no existing records were changed.
- PR #53 remains open and draft. No merge or deployment was performed.


## Follow-up confirmation — 2026-12-31

- Supabase organization details confirm the current plan is Free.
- Vercel team is Hobby; treat it as personal/non-commercial and unsuitable as the production plan for real emergency organizations.
- The evidence upload path now rejects deferred_local mode on Vercel/production. Local ClamAV remains development-only; production upload stays fail-closed until an approved cloud scanner is connected.
- Updated .env.example, evidence scanning README, cloud architecture, staging runbook, and legacy backup README to state the no-PC production boundary.
- No provider resources or credentials were changed, no Supabase migration was applied, and no deployment/merge occurred.


## Cloud scanner source implementation — 2026-12-31

- Added a provider-neutral HTTPS scanner adapter in the Flask Network module. It authenticates with a server-side bearer token, rejects redirects and non-HTTPS URLs, binds the verdict to the submitted SHA-256, validates the scanner signature version/timestamp, and fails closed on invalid or stale responses.
- The evidence health endpoint now checks the cloud scanner contract when configured. The Network migration and local SQLite compatibility schema include scanner provider/version/signature timestamp fields; upload/rescan paths persist this metadata.
- The endpoint and token are not configured; no scanner service is deployed. The adapter is implemented in source only and is not operationally verified.


## Shared PostgreSQL rate limiter source implementation — 2026-12-31

- Added a custom Flask-Limiter storage backend using the existing Supabase PostgreSQL connection pool and atomic fixed-window UPSERTs. Limiter keys are SHA-256 hashed before storage.
- Production with PostgreSQL now selects rescueiq-postgres:// by default; in-memory fallback requires both Vercel and DEMO_MODE.
- Added migrations/postgresql/004_rate_limit_storage.sql with RLS, service_role access, expiry index, and a pg_cron cleanup job.
- The migration has not been applied; backend is source-prepared and not operationally verified. The provider's existing RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT flag alone no longer enables in-memory production limits.


## Authentication and function security follow-up — 2026-12-31

- Read-only counts show 3 custom RescueIQ users in public.users and 0 Supabase Auth users in auth.users. The current app uses Flask session authentication; Realtime cannot safely authorize user subscriptions yet.
- Supabase Realtime publication remains empty. Keep SSE/REST polling fallback and do not grant browser/mobile roles direct access.
- The escalation function is not SECURITY DEFINER, but its search_path was unset. A reviewed migration 005_harden_escalation_search_path.sql has been prepared to pin pg_catalog, public. It has not been applied.


## Vercel environment scope follow-up — 2026-12-31

- Production and preview each have a separate RESCUEIQ_DATABASE_URL entry. Values were not decrypted, so the actual database identities and pooler configuration remain unverified.
- RESCUEIQ_ENV=production and RESCUEIQ_DEMO_MODE=0 are shared across production and preview. Preview therefore currently runs with production-mode behavior; this is fail-closed but not a fully separated preview profile.
- SECRET_KEY, CRON_SECRET, and RESCUEIQ_CRON_SECRET are each configured as one secret entry targeting both preview and production. Separate preview credentials should be created/rotated before untrusted feature-branch previews are enabled. No secret was decrypted, rotated, or changed.
- Supabase S3 access-key and secret-key entries are separately scoped to development, preview, and production; bucket and endpoint config values are shared across those scopes. Actual bucket mapping remains unverified.
- RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT=1 is present in both scopes, but the new code accepts this exception only when DEMO_MODE is enabled. Both scopes currently have DEMO_MODE=0, so production/preview use shared PostgreSQL storage by default when their database URL is configured.


## RLS and Storage policy audit — 2026-12-31

- Read-only inventory: 16 public tables; all 16 have RLS enabled, all have at least one policy, and none have FORCE ROW LEVEL SECURITY enabled.
- Existing public policies are backend service_role policies; there are no organization-aware authenticated-user policies. This is consistent with the current Flask-session/backend-only access model but does not enable direct browser/mobile access or Supabase Realtime.
- storage.objects has RLS enabled; no Storage object or bucket policies are present. The existing evidence bucket is private and accessed through server-side S3-compatible credentials, which bypass Storage RLS. Never expose those credentials to clients.
- No direct client-role access was added. The database connection role in Vercel was not inspected because the connection string was not decrypted. Review and replace any broad postgres-owner runtime credential with a dedicated least-privilege backend role before real emergency operations.


## Cloud-only provider reinspection — 2026-12-31 (supersedes earlier host-based status)

Inspection was read-only through the connected Vercel, Supabase, and GitHub accounts. No secrets were decrypted, no database DDL/data was changed, no Storage bucket or provider resource was created, no DNS changed, and no deployment or merge was performed.

### Vercel

- Existing project: `rescueiq-command-center` (ID `prj_JgawgZ2QPLyPBu3AtLe9fjibxrqA`) in the existing Hobby team. Do not create a duplicate.
- Framework is `flask`; project Function default region is `bom1` (Mumbai). Repository `vercel.json` sets the Flask Function maximum duration to 60 seconds and includes templates, static assets, migrations, and Python files.
- Existing project domains are attached. The latest observed deployment is READY, but its target is null; this is not evidence of a production deployment from this branch.
- Vercel Git deployment context reports zero linked Git projects for the team. The existing project is therefore not linked to `talhaali404/RescueIQ`; no PR preview automation is available. The connected tools can create a new linked project but explicitly cannot reconnect this existing unlinked project. Do not create a duplicate. Owner action required: in Vercel, authorize/install the GitHub integration and connect the existing `rescueiq-command-center` project to `talhaali404/RescueIQ`, preserving this project and its domains.
- 32 environment-variable entries are present across development, preview, and production. Names/scopes were inspected only; secret values were not decrypted. Existing names include `RESCUEIQ_DATABASE_URL`, `SECRET_KEY`, `CRON_SECRET`, `RESCUEIQ_CRON_SECRET`, Gemini, SMTP, admin bootstrap, and evidence S3 settings. Values, preview/production database identity separation, secret correctness, and actual bucket mapping remain unverified.
- `RESCUEIQ_EVIDENCE_SCAN_MODE` and `RESCUEIQ_RATE_LIMIT_STORAGE_URI` were not present in the environment-variable name inventory. `RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT` exists but its value was not read. Do not enable production until the PostgreSQL shared rate-limit backend is configured and verified.
- Project framework and region align with the source configuration. No project setting was changed.

### Supabase

- Existing project `RescueIQ` (`gacxujtqebnqhdrrmorm`) is ACTIVE_HEALTHY, PostgreSQL 17.12, region `ap-south-1` (Mumbai).
- Owning organization plan is Free. This does not include automatic provider database backups/PITR. This is a production-readiness blocker for the stated emergency-service objective unless a separate approved cloud backup solution is provisioned.
- The public schema currently contains 16 application tables. All 16 have RLS enabled; none has FORCE ROW LEVEL SECURITY. The inspected policies are backend `service_role`-only. These policies do not provide organization-aware direct-client authorization, and a service-role connection bypasses RLS. The runtime DB identity has not been inspected because the Vercel database secret was not decrypted.
- Applied migration history contains 9 entries through the existing RescueIQ core schema/security/evidence-bucket migrations. Network migrations `003`, `004`, and `005` are not recorded as applied. The live database has no Network tables in its public-table inventory. Do not apply these migrations to the populated project without an approved isolated staging target and verified backup.
- Existing bucket `rescueiq-organization-evidence` is private, has a 10 MiB size limit, and permits PDF/JPEG/PNG. It exists already; do not create a duplicate. The current app's Vercel upload limit is 3 MiB. Storage S3 credentials bypass Storage RLS and must remain server-only. Bucket/endpoint/credential correspondence in Vercel remains unverified because secret values were not read.
- An active provider-side Supabase Cron job named `rescueiq-escalation-db` runs `public.rescueiq_process_escalations()` every 30 seconds. This is an existing cloud scheduler and does not require the developer PC.
- The `supabase_realtime` publication currently contains no tables. Keep sensitive Realtime disabled until a verified Supabase Auth/JWT identity bridge and organization-scoped RLS policies exist.
- Supabase issues include a warning that `public.rescueiq_process_escalations()` has mutable `search_path`. Migration `005_harden_escalation_search_path.sql` is prepared in the feature branch but not applied. Two unused-index findings are informational; do not remove indexes without workload evidence.

### Cloud-only architecture decisions

- Windows Task Scheduler, local background workers, local ClamAV, local database backup execution, local Redis, and developer-PC filesystem paths are not production dependencies. Existing scripts/containers may remain development-only and must be clearly marked as such.
- Production malware scanning must use an approved HTTPS cloud scanner or isolated cloud scanning service. Until provisioned, uploads remain fail-closed; no evidence is approved when scanning is missing, stale, or failed.
- Production backup/export, AES-256-GCM envelope encryption, KMS key wrapping, off-site replication, retention, and isolated restore require a managed cloud job runner, independent object-storage destination, and managed KMS. None is currently provisioned. Do not implement `pg_dump` inside a Vercel request function or rely on Supabase Vault in the same project as independent disaster-recovery key escrow.
- The Supabase Free plan and Vercel Hobby plan are not accepted as the final tier for real emergency organizations or an uptime/security SLA. Any upgrade or billable third-party service requires explicit owner approval.

### Immediate Vercel owner action

Connect the existing Vercel project to the GitHub repository in the Vercel dashboard. This is an account-level integration action not exposed by the available connection tools. After the owner completes it, re-read project Git linkage, configure branch/environment separation, and verify preview deployment wiring. No deployment is authorized by this step.


## Monitoring and alert destination inspection — 2026-12-31

- The repository has application error logging and an alerts.py helper supporting Telegram/Slack/Discord webhooks.
- The Vercel environment inventory contains no RESCUEIQ_ALERT_WEBHOOK_URL, Telegram token/chat ID, or monitoring webhook destination. No alert recipient is configured.
- Vercel and Supabase dashboards provide basic platform visibility, but no independent 24/7 cloud monitor or verified alert delivery is configured.
- Do not claim alert delivery or create a webhook without an owner-approved destination. Cloud job, scanner, backup, and recovery alerts remain blocked until a destination is configured and delivery is verified.


## Production runtime and cloud malware-scanner source hardening — 2026-12-31

- [x] Hardened `app.py`: hosted production no longer loads a developer `.env` file and now fails fast unless `RESCUEIQ_DATABASE_URL` selects Supabase PostgreSQL. SQLite remains a development/demo backend only, regardless of production host.
- [x] Hardened `organization_network.py`: production and Vercel must use the configured authenticated HTTPS cloud scanner; local ClamAV fallback is explicitly disabled in production. Missing cloud scanner configuration fails closed.
- [x] Added `deploy/cloud-scanner/` container source implementing the existing RescueIQ cloud scanner HTTP contract using ClamAV, FreshClam signature refresh, private Unix socket, non-root container, authenticated requests, SHA-256 verification, 3 MiB request cap, bounded concurrency, signature-age checks, and fail-closed responses.
- [x] Added a Google Cloud Run service template with startup/liveness probes, 4 GiB memory, bounded scale/concurrency, Secret Manager token reference, and always-allocated CPU for signature refresh. This is a template only; no cloud project/resource, secret, image, service, or IAM binding was created.
- [blocked] Cloud Run scanner deployment requires an approved cloud project, Artifact Registry, Secret Manager secret, runtime identity/IAM, endpoint ingress/auth decision, and explicit approval for ongoing billable min-instance/CPU/memory usage. Vercel scanner URL/token are not configured.
- [ ] Next: continue Vercel configuration/environment matrix and Supabase least-privilege DB role review; then prepare cloud backup/export runner and KMS envelope workflow.
- [blocked] No tests/builds/lint/security scans or container build were run in this coding increment. No database migration, cloud provisioning, deployment, or merge. PR #53 remains open/draft.


## Cloud scanner and backup lifecycle source implementation — 2026-12-31

| Workstream | Source status | Provider/runtime status |
|---|---|---|
| Production database enforcement | IMPLEMENTED: production requires Supabase PostgreSQL; hosted production skips local .env | Vercel connection values still unverified |
| Malware scanner | IMPLEMENTED: non-root ClamAV/FreshClam HTTP scanner container, authenticated scan contract, SHA-256, 3 MiB cap, bounded concurrency, signature freshness, fail-closed | Cloud Run service, Secret Manager token, ingress/IAM, and Vercel URL/token not provisioned |
| Database backup | IMPLEMENTED: Cloud Run Job source; PostgreSQL 17 public-schema dump with exported consistent snapshot and per-table row counts | Cloud Run Job, independent GCS bucket, KMS key, Secret Manager values, and Scheduler not provisioned |
| Encryption | IMPLEMENTED: streaming AES-256-GCM, unique 12-byte nonce, wrapped random 256-bit DEK, AAD, ciphertext/plaintext hashes, KMS key version metadata | KMS key and IAM not provisioned; old key versions must remain enabled for retained artifacts |
| Backup publication | IMPLEMENTED: GCS create-only object, read-back decrypt/authentication, manifest/evidence integrity and pg_restore list before VALID marker | No backup has been executed; no VALID artifact exists |
| Retention | IMPLEMENTED: daily/weekly/monthly policy, latest recovery point protection, operation locks, audit intent/confirmation | Cloud Run Job/Scheduler and bucket retention/versioning not provisioned |
| Off-site replication | IMPLEMENTED: encrypted object copy to independent GCS bucket, destination read-back SHA, replica VALID marker, shared operation locks | Replica bucket in separate project and IAM not provisioned |
| Isolated restore | IMPLEMENTED: separate Cloud Run Job, explicit non-production target identity, empty-target guard, AES-GCM/KMS verification, evidence object restore, row-count/constraint checks and audit | No isolated target project, bucket, credentials, backup artifact or restore execution |
| Environment separation | AUDITED: 32 Vercel variables; DB/Gemini/admin entries have separate Preview/Production entries; SECRET_KEY/cron/base URL and evidence bucket config are shared | Secret rotation/splitting needs explicit approval; values were not decrypted |
| CI acceptance | PREPARED | Container build, cloud-service imports and scanner EICAR/clean smoke test still need a dedicated CI workflow and run |

### Cloud backup security boundaries

- Cloud backup includes only the application `public` schema plus the configured private evidence prefix. It deliberately does not dump Supabase-managed internal schemas.
- Backup uses an exported PostgreSQL snapshot for row counts and pg_dump consistency; use a direct or Session Pooler connection, never the transaction pooler.
- The backup DB identity must be read-only and able to see all rows under RLS (approved BYPASSRLS capability). It is separate from the application runtime DB identity.
- GCS primary and replica buckets must be in separately administered projects; KMS key administration must be separate from bucket administration. The wrapped DEK/key-version metadata stays in the encrypted envelope.
- Retention trusts only VALID markers written after successful read-back verification; it re-authenticates the newest recovery point and protects it before deletion. Restore, retention, and replication share generation-guarded per-backup operation locks.
- Restore requires an explicitly selected separate Supabase project, matching target project ref in the connection identity, and an empty public schema. It restores evidence objects into a separate private target bucket before restoring the database.
- All cloud artifacts are source templates only. No Cloud Run, GCS, KMS, Secret Manager, Cloud Scheduler, IAM, scanner, backup, replication, or restore resource was provisioned or executed.

### Vercel environment audit

See `docs/VERCEL_ENVIRONMENT_MATRIX.md`. The existing project has 32 entries. `RESCUEIQ_DATABASE_URL` has separate Preview/Production entries, but secret values were not read. `SECRET_KEY`, `CRON_SECRET`, `RESCUEIQ_CRON_SECRET`, `RESCUEIQ_PUBLIC_BASE_URL`, and evidence bucket/endpoint/region are shared across environments. Scanner and shared rate-limit variables are absent. Do not rotate or replace existing secrets without owner approval.

### Remaining owner blockers

1. Connect existing Vercel project `rescueiq-command-center` to `talhaali404/RescueIQ` through Vercel Settings → Git. No duplicate project was created.
2. Approve a Google Cloud project/provider and ongoing cost for Cloud Run, GCS, KMS, Secret Manager, Cloud Scheduler, and separate replica project.
3. Provide approved provider-side secrets through Secret Manager/Vercel UI; no credentials should be pasted into chat.
4. Provision a separate non-production Supabase project and private evidence bucket for migration, restore, RLS, and Realtime acceptance.

No tests, builds, lint, runtime acceptance, database migration, provider provisioning, deployment, or merge was performed in this source implementation increment. PR #53 remains open/draft.


## Supabase live RLS/Storage/Realtime audit — 2026-12-31

- Existing Supabase RescueIQ project is ACTIVE_HEALTHY in Mumbai on PostgreSQL 17.12.0.012. Existing application data is present; it is not an isolated staging target.
- All 16 current public tables have RLS enabled. Their only policy is a permissive `FOR ALL` policy for `service_role`; anon/authenticated have no SELECT privileges. The `postgres` and `service_role` roles have BYPASSRLS. The exact Vercel database login role was not inspected because its secret value was not decrypted.
- The Flask app uses custom BIGINT user IDs and a direct Psycopg database pool, not Supabase Auth JWTs. Therefore current RLS is backend-only and does not yet provide organization-aware tenant isolation. Network migration 003 also grants service_role access without tenant policies.
- Existing private Storage bucket `rescueiq-organization-evidence` is already provisioned, with a 10 MiB limit and PDF/JPEG/PNG MIME allowlist. No custom storage.objects policies were found; S3 credentials bypass Storage RLS and must remain server-only. Preview and Production currently share bucket configuration.
- Realtime has no custom policies and no application tables in `pg_publication_tables`; secure Supabase Realtime is not configured.
- Security Advisor reports mutable search_path for `public.rescueiq_process_escalations()`; live `pg_proc.proconfig` is NULL even though repository migration 005 exists and its version is in migration history. A new forward migration is required; no live change was made.
- Performance Advisor reports two unused indexes (informational only); Health Advisor has no findings.
- Full findings and safe next steps: `docs/SUPABASE_RLS_GAP_ANALYSIS.md`.

### Updated status corrections

| Component | Correct state |
|---|---|
| Supabase PostgreSQL | PROVISIONED; connection role and Vercel values not verified |
| Network schema | NOT APPLIED to live project; separate staging target required |
| Evidence bucket | PROVISIONED private; access/preview isolation acceptance pending |
| RLS | ENABLED but tenant-specific policy model NOT IMPLEMENTED |
| Realtime | NOT CONFIGURED; no publication tables or private-channel policies |
| Escalation function search_path | SECURITY FINDING OPEN; new forward migration required |

No SQL was changed, no migration was applied, and no existing data was modified during this audit.


## Shared rate limiting status correction — 2026-12-31

The application already implements a global PostgreSQL-backed fixed-window rate limiter. In production with Supabase PostgreSQL configured, `app.py` automatically changes the default `memory://` URI to `rescueiq-postgres://`; `rescueiq_rate_limit_storage.py` stores SHA-256 hashes of limiter keys and uses atomic PostgreSQL UPSERTs. The existing Supabase project already contains `public.rate_limit_counters` and the required index. This removes the need for a separate Redis service for rate limiting.

Status: IMPLEMENTED IN SOURCE / TABLE PROVISIONED / NOT OPERATIONALLY VERIFIED. The Vercel DB login role and cross-instance behavior have not been verified; no traffic/load test was run. Do not add `RESCUEIQ_RATE_LIMIT_STORAGE_URI` merely to activate this path—the production code selects it automatically when `RESCUEIQ_DATABASE_URL` is configured.


## Vercel project and environment review — 2026-12-31

### Existing project (no settings changed)

- Existing project found and reused for inspection: `rescueiq-command-center` (`prj_JgawgZ2QPLyPBu3AtLe9fjibxrqA`) under the existing Hobby team. No duplicate project was created.
- Framework is configured as Flask. Repository `vercel.json` declares Flask, a 60-second `app.py` function, Mumbai region `bom1`, and includes templates, static assets, migrations and Python modules. Project defaults also use `bom1`, 300-second default function timeout, and Fluid compute.
- Existing project domains include `rescueiqx.vercel.app` and `rescueiq-command-center.vercel.app`; no DNS or domain records were changed.
- Latest inspected deployment is READY but has `target=null` (not a Production target). Its Git metadata points to `talhaali404/RescueIQ`, branch `feature/national-emergency-network`, commit `de04eec554094505e2ee6cc68d9229e9cae69a2c`. This proves a Git-sourced preview deployment existed.
- Vercel's Git deployment-context lookup returned an empty `linkedProjects` list despite that deployment metadata. The current Git connection therefore needs owner-side confirmation. No linking operation was attempted because the available linking action can create/reuse a project and may trigger a preview deployment; it does not safely reconnect an existing unlinked project by name. Avoid duplicate projects and automatic deployment until the existing association is resolved.
- Existing project is marked `live=false` in the project API response. This is not proof of a production outage; the latest deployment is a ready preview deployment and no Production deployment was created in this review.

### Environment-variable inventory (names and targets only)

- `RESCUEIQ_DATABASE_URL`: separate Preview and Production entries exist; values were not decrypted. Both entries are sensitive. The actual DB login role and whether Preview uses an isolated database remain unverified.
- `RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID` and `RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY`: separate Development, Preview and Production sensitive entries exist. Values were not decrypted.
- `RESCUEIQ_EVIDENCE_STORAGE_PROVIDER`, `RESCUEIQ_EVIDENCE_S3_BUCKET`, `RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL`, `RESCUEIQ_EVIDENCE_S3_REGION`: currently shared across Development, Preview and Production. This does not prove the underlying bucket/credentials are isolated. Confirm bucket and account separation before real evidence is accepted in Preview.
- `SECRET_KEY`, `CRON_SECRET`, `RESCUEIQ_CRON_SECRET`, and `RESCUEIQ_ENV` currently target both Preview and Production. `RESCUEIQ_ENV` has value `production` for both environments. This appears to be an intentional safeguard to keep both hosted targets on PostgreSQL/production-mode behavior, but it also means Preview is treated as production by application runtime checks. Review and split only after defining the intended Preview security and database behavior; no value was changed.
- `RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT` is set to `1` for Preview and Production. Application code only honors this for Vercel demo mode; it does not override the production shared PostgreSQL/Redis requirement when demo mode is off. Still remove or set to `0` in Production after confirming DEMO_MODE is off and production DB rate limiting is healthy.
- Existing SMTP, Gemini, admin and gateway settings were inventoried by key/target only. Secret values were not requested, decrypted, printed, or changed. Some are Production-only and others have Preview counterparts.
- The WIF/Cloud Run variables required by `deploy/cloud-scanner/VERCEL_GCP_WIF.md` are not present in the inventory. Vercel OIDC enablement and Google WIF bindings are not yet verified.

### Current acceptance state

| Item | State |
|---|---|
| Existing project/framework | CONFIGURED; Flask |
| Function routing/runtime | CONFIGURED IN REPO; build/route behavior requires deployment verification |
| Git repository association | PARTIALLY EVIDENCED; latest deployment has Git metadata, team context reports no linked project |
| Environment variable separation | PARTIAL; DB and S3 credentials have separate targets, several shared runtime/security variables remain |
| Secret values | NOT INSPECTED; no secrets decrypted |
| WIF/OIDC | NOT CONFIGURED/VERIFIED |
| Production deployment | NOT AUTHORIZED; none initiated |
| PR #53 | OPEN; NOT MERGED |

No Vercel project settings, environment variables, domains, Git associations, or deployments were changed in this review.


### Scheduler endpoint URL validation hardening

The Supabase Cron migrations 007 and 008 now validate the Vault endpoint URL against an HTTPS hostname-only pattern before scheduling. The previous broad authority match could also accept userinfo, query-like authority text or fragments before the expected path; the stricter pattern accepts only a hostname and the exact expected endpoint path. Standard Vercel HTTPS hostnames are supported. Vault values remain uninspected and unchanged; neither migration has been applied.


## Escalation trigger method restriction — 2026-12-31

- The authenticated `/api/cron/escalations` route now accepts POST only, matching the Supabase `pg_net` scheduler request and avoiding an unnecessary GET-trigger surface.
- This is an application-source change only; no deployment, migration, schedule invocation or runtime acceptance was performed.


## Cloud scheduler heartbeat monitoring — 2026-12-31

- Added unauthenticated, minimal `GET /health/schedulers` status reporting for the evidence-rescan and SLA-escalation cloud schedules. It returns only per-scheduler healthy/degraded booleans and never exposes heartbeat timestamps or secrets.
- The endpoint checks persisted successful-workflow heartbeats against `RESCUEIQ_SCHEDULER_STALE_SECONDS` (default 180 seconds; accepted range 60–86400) and returns HTTP 503 when either heartbeat is missing/stale or configuration/database access fails.
- This is a monitoring endpoint only; it does not provision schedules, prove external alert delivery, or establish operational acceptance. Migrations 007/008 and Vault provisioning remain pending.


## Scheduler migration rerun safety — 2026-12-31

Migrations 007 and 008 now unschedule every existing `cron.job` row matching their owned job name before creating the replacement schedule. This avoids leaving duplicate invocations if a prior/manual state contains more than one same-named job. The change is source-only; neither migration was executed and no live cron job was changed.


## Scheduler readiness configuration gate — 2026-12-31

The `GET /health/schedulers` response now separates persisted execution heartbeats from required runtime configuration. In addition to fresh evidence-rescan and SLA-escalation heartbeats, it checks that the evidence cron secret and effective escalation cron secret each meet the 32-character minimum, and that the authenticated HTTPS cloud-scanner adapter reports ready. The response exposes booleans only; it never returns secret values or scanner credentials.

The endpoint returns HTTP 503 if any heartbeat is missing/stale or any required configuration is absent. This prevents an old heartbeat from being presented as sufficient evidence of current scheduler readiness when the cloud scanner or cron authentication is not configured. It remains a readiness signal, not proof of a successful external scan, notification delivery, or provider-side cron request. No tests, builds, deployment, migration, or runtime acceptance were performed for this source change.

## pg_net scheduler enqueue audit — 2026-12-31

Migration 009 adds a private `public.cloud_scheduler_requests` ledger and replaces the evidence-rescan and Flask SLA cron commands with versions that record the `pg_net` request ID and enqueue timestamp after each successful enqueue. The ledger stores no endpoint URL, header, secret, response body, or incident data. Rows older than seven days are pruned by the scheduled commands. RLS is enabled and direct access is revoked from public/anon/authenticated; the backend service role receives the required table/sequence privileges.

**Interpretation boundary:** a ledger row proves only that pg_net returned a request ID when enqueueing. It does not prove HTTP delivery, a 2xx Vercel response, scanner completion, or SLA notification delivery. The existing application heartbeat remains the completion signal. Provider-side inspection of pg_net response records is still required for delivery diagnostics.

Migration 009 is source-only and has not been applied. It validates both Vault URL/secret pairs before replacing either schedule inside one transaction, so a missing/invalid second configuration rolls back the first replacement and table creation. It removes all duplicate jobs with each exact owned job name before scheduling one replacement. No production database or cron job was changed.
