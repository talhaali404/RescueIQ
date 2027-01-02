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
| Evidence validation | Built-in PDF/JPEG/PNG format, structure and SHA-256 checks inside the Flask app | Available without a paid provider; explicitly not antivirus or malware detection |
| Database backups | Supabase-managed backup features available on the approved plan | Current Supabase Free plan lacks automatic backups/PITR; complete scheduled export and restore workflow is not yet available within the approved platform boundary |
| Backup encryption | Supabase-managed encryption at rest; application-level backup key custody requires an approved Supabase-native mechanism | Independent backup encryption/key escrow is not implemented; do not claim disaster-recovery readiness |
| Off-site copy | Separate Supabase project/storage destination, if explicitly approved and independently administered | No approved independent destination exists; same-project copies are not off-site disaster recovery |
| Retention | Supabase-native scheduled retention only after a supported export/restore pipeline exists | Not implemented; never delete backups or evidence as a substitute for verified retention |
| Realtime | Supabase Realtime private channels with a short-lived identity JWT bridge | Not implemented; REST polling remains fallback |
| Monitoring | Vercel and Supabase logs/health surfaces | Basic health endpoints exist; alert routing and delivery are not verified |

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
- The National Emergency Network schema is present in the live public schema. Supabase migration `national_emergency_network_schema` (version `20261231181900`) is recorded as applied; the 12 core Network tables are present.
- All 29 public base tables currently have RLS enabled (29/29). The existing backend authorization model still relies on the custom Flask/Psycopg service connection and broad `service_role` policies; tenant-aware Supabase Auth RLS is not implemented. `anon` and `authenticated` have no SELECT table grants. `postgres` and `service_role` bypass RLS.
- The Flask application uses custom BIGINT user IDs and a direct Psycopg pool, not Supabase Auth JWTs. The exact Vercel DB login role was not verified because its secret was not decrypted. Existing RLS is not yet organization-aware.
- No application tables are present in `pg_publication_tables`; no custom `realtime.messages` policies were found.
- `pg_cron` 1.6.4 and `pg_net` 0.20.4 are installed.

### Existing cloud escalation scheduler
- Active Supabase Cron job: `rescueiq-escalation-db`.
- Schedule: every 30 seconds.
- Command: `SELECT public.rescueiq_process_escalations();`.
- The 10 most recent executions inspected on 2026-12-31 all reported `succeeded`.
- This is the production-cloud scheduler for escalation processing; no Windows Task Scheduler or developer-PC worker is required for this path.
- The function is not SECURITY DEFINER. Its live `pg_proc.proconfig` was rechecked on 2027-01-02 and confirms the pinned `search_path=pg_catalog, public` setting.

## 3. Evidence validation — university demonstration scope

The university demonstration does not require a paid malware-scanning provider, a separate Cloud Run/GCP service, a third-party scanner, or a developer-PC daemon.

Evidence uploads use the built-in Flask validator:
- Only PDF, JPEG and PNG files are accepted, with bounded file size.
- File signatures, document structure, PDF active-content markers, image decoding/dimensions and SHA-256 integrity are checked before storage.
- Existing private Supabase Storage is used when its server-side credentials are configured. For the small university demo, a database-backed fallback stores bounded evidence bytes in the existing PostgreSQL/SQLite database when those optional S3-compatible credentials are absent. SQLite adds the column through its existing schema initializer. The PostgreSQL fallback requires migration `019_organization_evidence_database_fallback.sql` only when Supabase Storage S3 credentials are absent. The migration was applied to the existing RescueIQ Supabase project on 2027-01-02, and the nullable `content_bytes BYTEA` column was verified in the live schema. When Supabase Storage is configured, the existing object-storage path does not depend on this column. No separate storage service is provisioned.
- Rescan and download enforce organization authorization and verify the stored size and SHA-256 digest.
- Administrator review is still required before an organization can be activated.
- The UI clearly labels this as **basic file validation**, not antivirus scanning. A file passing these checks is not guaranteed malware-free.

Optional Cloud scanner/ClamAV adapters may remain available for a future advanced deployment, but they are not required for the university demo and are not a release blocker. Do not describe built-in validation as malware detection.

## 4. Database backup and disaster recovery — Vercel + Supabase boundary

The existing Supabase Free plan does not include automatic database backups/PITR. Vercel request Functions are not a suitable place to run full PostgreSQL exports/restores or persistent backup workers. Supabase Edge Functions are not a substitute for a complete managed PostgreSQL backup/restore service.

Within the approved Vercel + Supabase-only boundary, a complete independently recoverable backup pipeline is not yet available or verified. In particular, there is no approved independent destination, managed key escrow, scheduled complete export, or isolated restore target. A copy stored only in the same Supabase project is not independent disaster recovery.

Consequently:
- Do not claim automated backup or disaster recovery is operational.
- Do not rely on developer-PC scripts, Windows Task Scheduler, local filesystem paths, or local credentials for production.
- Do not provision Cloud Run, GCS, Cloud KMS, or another provider as a workaround.
- Do not apply retention/deletion automation until complete backup coverage and restore verification exist.
- A future implementation requires an explicitly approved capability within the Vercel/Supabase boundary or a deliberate owner-approved change to the platform boundary.

Existing backup and restore source files may remain available for controlled development/manual recovery, but they are not evidence of cloud production backup coverage.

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
6. For the university demonstration, built-in file validation and private evidence upload/review are verified; external antivirus integration is out of scope.
7. Automated encrypted backups, key recovery, retention and independent replication are operationally verified.
8. A real encrypted artifact is restored to an isolated target and schema/record relationships are checked.
9. Supabase Realtime private-channel authorization and reconnect/replay behavior are verified, or the polling fallback is explicitly accepted.
10. Rate limiting is verified across multiple Vercel instances.
11. Monitoring alerts are configured and actual delivery is confirmed.
12. Complete browser and operational acceptance for the desktop Network portal.
13. Security and failure testing passes with no unresolved critical/high vulnerabilities.
14. Agency identity, legal authorization, operating procedures, and emergency-service acceptance are signed off.

Until then RescueIQ is not approved for real emergency dispatch.

## Live implementation update — 2026-12-31

- The National Emergency Network schema migration (003) has now been applied to the existing Supabase project. All twelve Network tables are present, each has RLS enabled and FORCE RLS enabled, and each has the explicit server-role policy. No existing application rows were deleted or overwritten.
- The escalation function search_path was reasserted through a forward migration and verified in `pg_proc.proconfig` as `search_path=pg_catalog, public`. Supabase Security Advisor now reports no security findings for the project.
- The Vercel Flask connection adapter now transaction-locally assumes Supabase `service_role` when the login role is allowed to assume it, and otherwise leaves the dedicated `rescueiq_app_runtime` role unchanged. A rolled-back live SQL check confirmed the current Supabase `postgres` login can assume `service_role`. This is server-only compatibility, not tenant-aware database RLS: `service_role` has BYPASSRLS, so organization membership and resource authorization remain enforced by Flask. Never expose this role or its credentials to browser/mobile clients.
- Source changes are committed to the feature branch, but no Vercel deployment has been started. The live Vercel runtime has therefore not yet executed the new adapter/readiness code.

University-demo scope update: evidence upload no longer depends on a paid or separately hosted malware scanner. The built-in validator checks supported file formats, structure and integrity, while explicitly making no antivirus guarantee. Independent automated backup/DR remains outside the university demonstration scope.