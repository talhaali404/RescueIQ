> **HISTORICAL / SUPERSEDED:** This document contains an earlier no-purchase profile that used a local Windows ClamAV worker, local backup scripts, and developer-PC operations. Those instructions are not an approved production architecture and must not be followed for production. The current target is cloud-only; see [CLOUD_NATIVE_PRODUCTION_ARCHITECTURE.md](CLOUD_NATIVE_PRODUCTION_ARCHITECTURE.md). Local scripts may remain for development only.

# RescueIQ Cloud-Native Architecture — Vercel + Supabase

Date: 2026-12-31  
PR: #53 — `feature/national-emergency-network`  
Status: Architecture and provider inspection prepared; production cloud services are not yet fully provisioned or operationally verified.

## Non-negotiable runtime boundary

Production must run independently of the developer's personal computer. Windows Task Scheduler, local background workers, local ClamAV, local PostgreSQL/SQLite, local Redis, local backup execution, and developer-PC filesystem paths are development-only and must never be required for production operations.

## Existing cloud resources observed

### Vercel

- Existing project: `rescueiq-command-center`; do not create a duplicate.
- Team plan: Hobby.
- Framework: Flask.
- Function region: Mumbai (`bom1`).
- Existing project domains are attached.
- Latest observed deployment is READY with no target indicated; this does not prove the feature branch is deployed or production-ready.
- Git deployment context reports no linked projects for the team. The existing project is not connected to `talhaali404/RescueIQ`. The available integration action cannot reconnect an existing unlinked project. Owner must authorize GitHub integration and connect the existing project in the Vercel dashboard.
- 32 environment-variable entries exist across development, preview, and production. Only names and scopes were inspected; secret values were not decrypted. Actual database URLs, secret correctness, and preview/production data separation remain unverified.
- Repository `vercel.json` configures Flask, Mumbai region, 60-second Function duration, and application files required at runtime.

### Supabase

- Existing project `RescueIQ`: ACTIVE_HEALTHY, PostgreSQL 17.12, Mumbai (`ap-south-1`).
- Organization plan: Free. Automatic provider database backups/PITR are not included; this is not an acceptable final backup posture for real emergency operations.
- Existing database contains 16 public application tables. All have RLS enabled, none FORCE RLS. Existing policies are backend `service_role`-only; these do not provide tenant-scoped direct-client authorization.
- The live Supabase migration history currently includes `national_emergency_network_schema`, and the live public schema inventory confirms that the National Emergency Network tables are present. Older notes in this document referring to unapplied Network migrations 003–005 are historical and must not be treated as the current database state. This confirms schema presence only; it does not establish full application-level operational acceptance.
- Existing private Storage bucket `rescueiq-organization-evidence` exists with a 10 MiB limit and PDF/JPEG/PNG allowlist. Do not create a duplicate. S3 credentials bypass Storage RLS and must remain server-only.
- An active provider-side Supabase Cron job runs `public.rescueiq_process_escalations()` every 30 seconds.
- Realtime publication currently contains no tables. Keep it disabled for sensitive Network data until a Supabase Auth/JWT identity bridge and tenant RLS policies are verified.
- Security Advisor reports a mutable search_path warning for `public.rescueiq_process_escalations()`; migration 005 is prepared but not applied.

## Architecture target

| Capability | Target | Required safety property |
|---|---|---|
| Application hosting | Existing Vercel Flask project | Git-linked previews; production and preview secrets/data isolated |
| Database | Existing Supabase PostgreSQL | No second production database; dedicated least-privilege backend role; TLS/pooling |
| Evidence | Existing private Supabase Storage bucket | Server-mediated authorization; tenant isolation; no public objects |
| Malware scanning | Approved cloud scanner or isolated managed cloud scanning service | Private quarantine; fail closed on missing/stale/failed scans |
| Scheduling | Supabase Cron or managed cloud scheduler | Cloud-side execution only; signed/idempotent job triggers |
| Backups | Managed cloud backup/export job | Consistent PostgreSQL export; independently stored encrypted artifacts |
| Encryption | AES-256-GCM envelope encryption + managed KMS | Fresh DEK and unique nonce per backup; wrapped keys; versioned recovery |
| Off-site copy | Independent cloud object-storage account/project | Separate credentials, encryption, integrity verification, retention |
| Recovery | Isolated cloud restore runner and non-production target | Never restore over live production; verify schema/records/constraints |
| Rate limiting | Shared PostgreSQL counters or managed distributed service | No per-instance memory-only production counters |
| Realtime | Supabase Realtime private channels after Auth/JWT bridge | Organization-scoped RLS; REST/SSE fallback during rollout |
| Monitoring | Vercel/Supabase logs plus cloud alerting | Confirmed alert delivery and actionable runbooks |

## Important implementation boundaries

- Vercel request Functions are not long-running worker hosts. Do not run full database dumps/restores, persistent scanners, or daemons inside a request invocation.
- Supabase Edge Functions are suitable for bounded orchestration/API work, not as a substitute for a persistent ClamAV daemon or a full PostgreSQL backup/restore runtime.
- Supabase Free has no automatic backup/PITR. A complete backup plan requires an independently controlled destination and managed execution. A copy inside the same Supabase project is not off-site disaster recovery.
- Supabase Vault inside the primary database is not independent KMS/key escrow for a failure affecting that project.
- The current Flask authentication uses custom sessions, not Supabase Auth JWTs. Do not expose sensitive tables to Realtime or create public channels as a shortcut.
- The cloud scanner adapter is source-prepared, but no provider endpoint/token has been approved or configured. Until then, evidence upload/approval remains fail-closed.
- Migrations 003–005 are source-prepared only. Do not apply them to the populated RescueIQ project without explicit approval and a verified recovery point. Use an isolated staging project first.
- The PostgreSQL shared rate-limit backend and migration 004 are source-prepared only. Do not re-enable the Vercel in-memory limiter for real production traffic.

## Cost and authorization boundary

The existing Vercel team is Hobby and the Supabase organization is Free. These tiers are not the final production target for real emergency organizations or an uptime/security SLA. Managed scanning, independent cloud backup storage, KMS, cloud job runners, higher provider tiers, and isolated restore environments may incur charges. Do not provision, purchase, or upgrade without explicit owner approval. No provider resources, secrets, schema, data, DNS, deployment, or merge were changed in this inspection.

## Next steps

1. Owner connects the existing Vercel project to the GitHub repository; do not create a duplicate.
2. Verify Vercel environment values/scopes in the dashboard without exposing secrets; configure a least-privilege backend database identity.
3. Prepare isolated staging migration and RLS acceptance for Network and shared rate limiting.
4. Select/approve a cloud malware scanner and managed backup/KMS/off-site destination.
5. Implement and verify cloud job orchestration, retention, replication, and isolated restore.
6. Implement Supabase Auth/JWT tenant bridge before private Realtime.
7. Configure cloud monitoring and perform non-production security/failure acceptance.
8. Complete browser and operational acceptance for the desktop Network portal.

PR #53 stays open and draft. No merge or deployment is authorized by this document.


## Current cloud-native implementation update — 2026-12-31

The original no-purchase Free/Hobby architecture remains unsuitable as final production infrastructure. Earlier source templates for Cloud Run, GCS and Cloud KMS exist in the repository, but they are outside the owner's approved Vercel + Supabase-only production boundary and must not be provisioned or treated as the target architecture. They are retained as non-target historical assets only. The developer PC is not part of the production runtime. The current platform constraints and unresolved scanner/backup blockers are documented in `docs/CLOUD_NATIVE_PRODUCTION_ARCHITECTURE.md`.


## Supabase live-state correction — 2026-12-31

The existing RescueIQ Supabase project already has a private `rescueiq-organization-evidence` bucket (10 MiB, PDF/JPEG/PNG). It does not yet have the Network schema or app-table Realtime publication. Existing public tables have RLS enabled but only broad service_role policies; this is not tenant-specific RLS. The Flask app uses BIGINT custom user IDs and a direct Psycopg pool, so a reviewed identity bridge and a non-BYPASSRLS application role are required before claiming organization-level RLS. See `docs/SUPABASE_RLS_GAP_ANALYSIS.md`. No live database changes were made.
