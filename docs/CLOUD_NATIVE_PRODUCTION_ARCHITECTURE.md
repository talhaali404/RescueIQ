# RescueIQ Cloud-Native Production Architecture

**Status:** target architecture and source preparation only. This document does not claim production acceptance.  
**Branch:** `feature/national-emergency-network`  
**PR:** #53 — keep OPEN and DRAFT.  
**Runtime invariant:** no production service, scheduled task, scanner, database, or backup process may depend on the developer's PC.

## 1. Target topology

| Layer | Target | Status |
|---|---|---|
| Web/API | Existing Vercel Flask Python Function, Mumbai region | Project exists; GitHub link missing; deployment not authorized |
| Primary database | Existing Supabase PostgreSQL, Mumbai | Provisioned; Free plan; DB connection runtime not verified |
| Evidence | Existing private Supabase Storage bucket | Provisioned; access and Preview isolation acceptance pending |
| Escalation scheduling | Supabase pg_cron calling database function | Provisioned and operationally verified |
| Global API rate limits | Shared Supabase PostgreSQL counter table | Implemented in source; runtime/cross-instance acceptance pending |
| Malware scanning | Isolated Cloud Run scanner with ClamAV; Vercel OIDC → Google Workload Identity Federation | Source and deployment templates prepared; GCP resources not provisioned |
| Database backups | Cloud Run Job + Cloud Scheduler + GCS + Cloud KMS | Source and deployment templates prepared; GCP resources not provisioned |
| Backup encryption | AES-256-GCM with KMS-protected data keys and key-version metadata | Implemented in source; KMS configuration and recovery drill pending |
| Off-site copy | Separate GCS bucket/project and independent credentials | Source prepared; destination not provisioned |
| Retention | Scheduled cloud retention job with integrity and last-known-good safeguards | Implemented in source; scheduler/resource acceptance pending |
| Realtime | Supabase Realtime private channels with a short-lived identity JWT bridge | Not implemented; REST polling remains fallback |
| Monitoring | Vercel/Supabase dashboards plus Cloud Monitoring alerts | Basic health endpoints and templates prepared; alert delivery not verified |
| Android | GitHub Actions cloud build; physical-device acceptance | Build workflow prepared; build pending; no physical device acceptance |

## 2. Confirmed live provider state (read-only inspection, 2026-12-31)

### Vercel
- Existing project: `rescueiq-command-center`.
- Team plan: Hobby.
- No GitHub repository link was present for `talhaali404/RescueIQ`.
- Existing project/environment settings were inspected without decrypting secret values.
- No project was created, no environment secret was read or replaced, and no deployment was started.
- Linking GitHub may automatically trigger a deployment; therefore it remains blocked until deployment permission is explicitly granted.

### Supabase
- Existing project: `RescueIQ`, ref `gacxujtqebnqhdrrmorm`, Mumbai (`ap-south-1`), PostgreSQL 17.12.0.012, `ACTIVE_HEALTHY`.
- Organization plan: Free.
- Existing application data is present. This project is not a staging or restore target.
- A second inactive project exists but is not identified/approved as RescueIQ staging; do not use it without owner confirmation.
- Existing private bucket `rescueiq-organization-evidence` is already provisioned (`public=false`, 10 MiB limit, PDF/JPEG/PNG allowlist).
- The Network schema is absent from the live public schema. Migration 003 has not been applied.
- All 16 existing public tables have RLS enabled, but only broad `service_role` policies exist. `anon` and `authenticated` have no SELECT table grants. `postgres` and `service_role` bypass RLS.
- The Flask application uses custom BIGINT user IDs and a direct Psycopg pool, not Supabase Auth JWTs. The exact Vercel DB login role was not verified because its secret was not decrypted. Existing RLS is not yet organization-aware.
- No application tables are present in `pg_publication_tables`; no custom `realtime.messages` policies were found.
- `pg_cron` 1.6.4 and `pg_net` 0.20.4 are installed.

### Existing cloud escalation scheduler
- Active Supabase Cron job: `rescueiq-escalation-db`.
- Schedule: every 30 seconds.
- Command: `SELECT public.rescueiq_process_escalations();`.
- The 10 most recent executions inspected on 2026-12-31 all reported `succeeded`.
- This is the production-cloud scheduler for escalation processing; no Windows Task Scheduler or developer-PC worker is required for this path.
- The function has an open mutable-search-path security finding: live `pg_proc.proconfig` is NULL. The function is not SECURITY DEFINER. A new forward migration must pin its search path and verify the resulting catalog state.

## 3. Cloud malware scanning

Production evidence scanning must use the cloud scanner path only:
1. Vercel uploads evidence to the private pending area and records an UNKNOWN scan state.
2. The Vercel function obtains a short-lived Google identity token through Vercel OIDC and Workload Identity Federation; no service-account key file is stored in the repository.
3. Cloud Run IAM authenticates the scanner request. A separate application token provides an additional service-level check.
4. The isolated scanner passes the actual uploaded bytes to ClamAV and enforces signature freshness, request size limits and timeouts.
5. Only a verified CLEAN result can promote the evidence. Scanner outage, stale signatures, timeout, invalid response or malware detection remains fail-closed; approval/download stays blocked.

Prepared in source: scanner container, health endpoint, request authentication, Vercel OIDC/WIF token exchange, bounded scan client and CI smoke workflow.  
Not provisioned: GCP project/service account, Workload Identity pool/provider, Cloud Run service, Secret Manager values, IAM bindings, Vercel OIDC setting and environment variables. No GCP resource or paid service was created.

## 4. Cloud backup and disaster recovery

Production backup path:
1. Cloud Scheduler starts a Cloud Run backup job on the approved cadence.
2. The job connects to Supabase PostgreSQL using a server-only secret and exports the declared database coverage manifest.
3. Backup data is encrypted using AES-256-GCM with a unique nonce and authenticated metadata. Data-encryption keys are protected by Cloud KMS; key version identifiers are retained for recovery.
4. The complete encrypted artifact is uploaded to a private GCS primary bucket and verified by size, digest and authenticated metadata before publication.
5. A separate replication job copies the encrypted artifact to an independently controlled destination and verifies the copied bytes.
6. Retention removes only authenticated, eligible artifacts and protects the last known-good recovery point and any active restore.
7. Recovery retrieves the artifact and matching KMS key version, authenticates/decrypts it, and restores only into a separate non-production Supabase/PostgreSQL target. Schema, record counts, constraints and relationships are then checked.

Prepared in source: Cloud Run Job images, Cloud Scheduler templates, AES-256-GCM envelope, KMS integration, GCS upload, off-site replication, integrity inventory, retention and isolated restore helpers.  
Not provisioned or verified: GCP project, KMS key ring/key, primary and replica buckets, service accounts/IAM, Secret Manager values, Cloud Scheduler jobs, separate staging database, real backup artifact, decryption or restore drill.

Supabase Free does not include automatic daily database backups or PITR. The cloud backup system is therefore an independent required control, not an assumption about provider backups.

## 5. Rate limiting and realtime

- Production code automatically selects the shared `rescueiq-postgres://` rate-limit backend when Supabase PostgreSQL is configured and no explicit shared backend is supplied. The existing `public.rate_limit_counters` table is present. This avoids a separate Redis service in the Vercel/Supabase profile.
- This is source/table readiness, not proof of cross-instance runtime behavior. The exact Vercel DB role and concurrency acceptance remain pending.
- Supabase Realtime is not currently configured for RescueIQ application tables. Before enabling it, implement a server-issued short-lived JWT bridge that maps the Flask BIGINT user ID into a signed claim, then create private-channel policies and publication tables. Do not expose the service-role key or use public channels for organization/dispatch data.
- Until then, database-backed REST polling remains authoritative and is the fallback.

## 6. Security and data isolation

Required before production:
- Use a dedicated database runtime role with `NOBYPASSRLS`; do not run normal Vercel request traffic as `postgres` or `service_role`.
- Add a reviewed transaction-safe identity bridge for the Flask session user and organization membership.
- Add organization-aware SELECT/INSERT/UPDATE/DELETE RLS policies for Network tables and matching policies for sensitive existing tables.
- Keep `anon`/`authenticated` direct access revoked unless a separate client-auth model is deliberately implemented.
- Keep Supabase S3 credentials server-only; they bypass Storage RLS. Separate Preview and Production evidence storage/credentials before Preview can handle real evidence.
- Fix `public.rescueiq_process_escalations()` search_path in a new forward migration and verify `pg_proc.proconfig` plus Security Advisor.
- Review Vercel environment variables without printing secret values. Split shared Preview/Production secrets and storage settings after owner-approved secret provisioning.

Detailed live findings: `docs/SUPABASE_RLS_GAP_ANALYSIS.md`.

## 7. Provider-plan and production-suitability blockers

The connected accounts currently report Vercel Hobby and Supabase Free:
- Vercel Hobby terms limit use to personal or non-commercial use. That is not an acceptable hosting plan for a real emergency organization.
- Supabase Free projects can pause after a week of low activity and do not include automatic database backups or PITR.
- Supabase Free also has smaller database/storage quotas and no production support/SLA.

These limitations mean the current account tiers are suitable only for development/demo/controlled staging, not real emergency operations. Do not purchase or upgrade anything without explicit owner authorization. A production launch requires an approved commercial hosting and database plan, or an alternative provider architecture with an appropriate SLA.

Official plan references:
- https://vercel.com/legal/terms
- https://vercel.com/docs/schedules/cron-jobs/manage-cron-jobs
- https://supabase.com/pricing
- https://supabase.com/docs/guides/platform/backups
- https://supabase.com/docs/guides/platform/free-project-pausing

## 8. Release and cost boundaries

- No production deployment.
- No PR merge.
- No production DNS change.
- No live database migration or data modification.
- No paid resource purchase or billable cloud resource provisioning.
- No secret values printed, copied into Git, or replaced.
- PR #53 remains OPEN/DRAFT.
- Source changes and CI builds are not proof of provider provisioning or operational acceptance.

## 9. Final acceptance criteria

Do not declare production-ready until all of the following have actual evidence:
1. Approved Vercel project is linked to GitHub without an unapproved deployment; Production and Preview are isolated.
2. Correct commercial hosting/database plan and quotas are approved.
3. Supabase connection role is least-privilege and runtime-tested.
4. Network schema is migrated in staging, then separately approved for production.
5. Tenant-aware RLS and private Storage access are tested with multiple synthetic organizations.
6. Cloud scanner is provisioned and clean/infected/unavailable/stale-signature paths are verified.
7. Automated encrypted backups, key recovery, retention and independent replication are operationally verified.
8. A real encrypted artifact is restored to an isolated target and schema/record relationships are checked.
9. Supabase Realtime private-channel authorization and reconnect/replay behavior are verified, or the polling fallback is explicitly accepted.
10. Rate limiting is verified across multiple Vercel instances.
11. Monitoring alerts are configured and actual delivery is confirmed.
12. Android cloud build passes; physical-device acceptance is recorded separately when a device is available.
13. Security and failure testing passes with no unresolved critical/high vulnerabilities.
14. Agency identity, legal authorization, operating procedures, and emergency-service acceptance are signed off.

Until then RescueIQ is not approved for real emergency dispatch.
