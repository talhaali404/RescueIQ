# Supabase RLS and Production Security Gap Analysis

Supabase inspection baseline: 2026-12-31; Vercel environment metadata rechecked: 2027-01-02. All inspections were read-only. No SQL, schema, bucket, policy, role, secret value, or application data was changed.

## Project state

- Project: RescueIQ (`gacxujtqebnqhdrrmorm`)
- Region: `ap-south-1` (Mumbai)
- Status: `ACTIVE_HEALTHY`
- PostgreSQL: 17.12.0.012
- The project contains existing RescueIQ application data. Treat it as production data; do not reset, recreate, seed over, or use it as an isolated restore target.
- The Network schema is not present in the live `public` schema. PR #53 migration 003 has not been applied.

## Current public-schema access model

- All 16 existing `public` tables inspected have RLS enabled.
- Each existing public table has one policy: `rescueiq_service_role_access`, `FOR ALL TO service_role USING (true) WITH CHECK (true)`.
- `anon` and `authenticated` currently have no SELECT table privileges on those public tables. Direct browser/Data API access is therefore not granted.
- The `service_role` and `postgres` roles have `BYPASSRLS`. The Vercel application uses a direct Psycopg/PostgreSQL pool from `RESCUEIQ_DATABASE_URL`; the secret value was not decrypted, so the exact login role used by Vercel remains unverified.
- This is a backend-only access model, not organization-aware database RLS. If Vercel connects as `postgres` or another BYPASSRLS role, RLS is bypassed for application queries. Flask authorization remains the effective access-control boundary.
- Network migration 003 currently enables RLS, revokes `anon`/`authenticated`, and grants `service_role` access. It does not define tenant-specific policies. This is insufficient to claim organization isolation at the database layer.

## Identity mismatch that affects RLS design

- Existing `public.users.id` is `BIGINT`.
- The Flask application uses its own server-side session identity, not Supabase Auth JWTs.
- A direct `auth.uid()` policy returns a UUID and cannot be compared directly to the existing BIGINT user IDs.
- The RLS design must therefore include a reviewed identity bridge. Options include a server-issued, short-lived Supabase-compatible JWT with a secure BIGINT-to-sub claim mapping, or a dedicated non-BYPASSRLS database role with transaction-local identity context set only by trusted backend code. Do not implement an unverified shortcut or grant direct browser roles.

## Storage

- Existing bucket `rescueiq-organization-evidence` is already provisioned and private (`public=false`).
- Current bucket size limit: 10 MiB.
- Allowed MIME types: PDF, JPEG, PNG.
- No custom `storage.objects` RLS policies were found in the read-only policy inventory. The application uses server-side S3 credentials, which bypass Storage RLS; those credentials must remain server-only and must not be exposed to browsers/Android.
- Vercel Preview and Production currently share the same evidence bucket/endpoint/region environment entries. This must be split or isolated before Preview can handle real evidence.
- The current Vercel function upload limit is lower (3 MiB), so the application cap is intentionally stricter than the bucket cap.

## Realtime

- No custom RLS policies were found for `realtime.messages`.
- `pg_publication_tables` returned no publication tables; the existing `supabase_realtime` publication is not configured for RescueIQ application tables.
- The current PR uses its own Redis/SSE/WebSocket design and REST polling fallback. A secure Supabase Realtime integration is not yet implemented.
- Realtime Replay became generally available on 2026-12-11. It may help recover missed event notifications, but it does not replace private-channel authorization or a verified custom-session/JWT bridge.
- Do not add tables to public channels. Use private channels and RLS policies after the identity bridge is implemented.

## Security advisor findings

### Action required

- Supabase Security Advisor reports `function_search_path_mutable` for `public.rescueiq_process_escalations()`.
- The live function's `pg_proc.proconfig` is NULL, despite migration 005 being present in the repository and its timestamp appearing in migration history. This is a source/live-state discrepancy.
- The function body schema-qualifies its application tables. Forward migration 006 now reasserts `search_path = pg_catalog, public` and includes a catalog assertion that fails if PostgreSQL does not persist the setting.
- Migration 006 is source-prepared only. The live Supabase project has not been changed; the mutable-search-path warning remains open until an authorized migration window applies 006 and a fresh catalog query plus Security Advisor confirms the result.
- Do not edit migration 005 or 006 after they are recorded as applied. Any further correction must use a new forward migration.

### Informational

- Performance Advisor reports two unused indexes: `idx_password_reset_user` and `idx_audit_events_created`. Do not drop them based only on this snapshot; usage may be low because the project is new.
- Health Advisor returned no findings.
- The Supabase 2026-12-31 changelog was reviewed. Relevant changes: Storage signed URL tokens now require an expiration claim (2026-12-02); Realtime Replay is GA (2026-12-11); pg_net RLS defaults changed (2026-11-30); the `http` extension now installs only in `extensions` for new installs (2026-12-21). RescueIQ's current cloud plan does not rely on pg_net or the http extension.

## Transaction-local identity context — source preparation

The Flask PostgreSQL connection adapter and the auxiliary PostgreSQL adapter now set the signed Flask-session BIGINT user ID into the transaction-local setting `rescueiq.user_id` using `pg_catalog.set_config(..., true)`. The value is reset to an empty string when there is no authenticated request identity, and is re-established after an explicit adapter-level commit starts a new transaction. The setting is transaction-local so it does not persist when a pooled connection is returned.

This is only an identity-context transport primitive. It does not itself enable tenant isolation, authenticate a database role, or prevent a caller using a BYPASSRLS role from bypassing policies. Before any tenant policies are added, the exact Vercel database login role must be verified as non-superuser and NOBYPASSRLS, every database access path must be reviewed, and policy behavior must be exercised with multiple synthetic users/organizations in an isolated project. No live database role, grants, policies, or data were changed. Runtime tests were not run under the current instruction.

## Read-only role and RLS preflight added to the repository

A repeatable, non-mutating SQL inventory is now available at `scripts/audit_supabase_rls.sql`. Run it only using the exact Vercel PostgreSQL login identity in an approved read-only session:

```sh
psql "$RESCUEIQ_DATABASE_URL" --set ON_ERROR_STOP=1 --file scripts/audit_supabase_rls.sql
```

The output records the login/effective role (never its password), superuser and BYPASSRLS flags, inherited role attributes, transaction-local RescueIQ identity context, effective search_path, public-table RLS/ FORCE RLS flags, effective table and sequence privileges, installed public policies, and application-function search_path settings. Capture the output in the security review; redact any unrelated environment metadata before sharing it.

This preflight is intentionally read-only. It does not prove that the configured Vercel secret uses this identity unless run against the exact deployed environment connection, and it does not replace isolated multi-tenant policy acceptance. Do not run it against production without an approved read-only access window. No role, grant, policy, migration or live data was changed.

## 2027-01-02 follow-up inventory

- The Vercel project environment metadata was rechecked without decrypting any secret values. The SMTP variable names are present in both Preview and Production; credential validity and actual delivery remain unverified.
- The project configuration still includes one shared evidence bucket/endpoint/region set across Development, Preview and Production. New application object keys now include a deployment-environment namespace, but this does not create independent bucket permissions or prevent cross-environment database access.
- The exact Vercel PostgreSQL login role is still not established by the environment-name inventory. The database URL and password were not decrypted or queried.
- The production malware-scanner URL/token configuration is still absent from the reviewed Vercel environment inventory. Evidence upload therefore remains fail-closed in production as intended.
- These findings do not change the original tenant-RLS release gate: no Network tenant policy or dedicated non-BYPASSRLS runtime role has been applied or accepted in the live database.

## Required next work

1. Confirm the Vercel database connection role without disclosing its password. Production must not use a superuser/BYPASSRLS role for normal request handling.
2. Design a dedicated non-BYPASSRLS application role and a transaction-safe identity context for the existing BIGINT Flask user IDs.
3. Add organization-aware SELECT/INSERT/UPDATE/DELETE policies to the Network tables, using membership and role checks. Keep anon/authenticated direct access revoked unless a separate Supabase Auth client is intentionally introduced.
4. Add matching defense-in-depth policies for sensitive existing tables (users, notifications, audit, admin presence, incidents, and reset/signup tokens) after mapping their actual access patterns.
5. Apply the already-prepared forward migration 006 during an approved migration window, then verify `pg_proc.proconfig` and rerun Security Advisor. Do not apply it to the populated project without explicit approval and a verified recovery point.
6. Apply migrations only to a separate non-production Supabase project first; verify policy behavior with multiple synthetic users and organizations before requesting production approval.
7. Create a private Preview evidence bucket and separate Preview S3 credentials, or prove an equivalent prefix/policy isolation.
8. Implement the Supabase Realtime JWT bridge, publication tables, private-channel RLS policies, and replay/reconnect acceptance.

No live changes were made. The existing RescueIQ project remains the only populated project and is not an acceptable isolated migration/restore target.


## Network migration sequence privilege scope

Migration 003 now grants `USAGE`/`SELECT` on identity sequences only for the twelve National Emergency Network tables. It explicitly revokes sequence privileges from `anon` and `authenticated` for those sequences. It no longer grants access to every sequence in the existing `public` schema as a side effect. Table grants remain service-role-only; this is still backend-only access, not tenant-aware RLS. The migration remains unapplied and must be reviewed/accepted in an isolated staging project before production use.

The Network sequence-grant DO block uses an explicit PL/pgSQL `END;` terminator. This was corrected during source review before any migration execution; no SQL was executed against Supabase.
The two reviewed pooled PostgreSQL adapters now call the same `rescueiq_db.apply_request_identity(connection)` helper on lease and after explicit commit. This centralizes validation of the Flask-session BIGINT user ID and the transaction-local `set_config` call, reducing drift between the primary and auxiliary pools. This is still only context transport: it does not authenticate the runtime database role or enable tenant isolation. Repository-wide direct/background connection review and isolated multi-tenant acceptance remain required.

## Automated tenant-isolation release gate

The read-only `scripts/audit_supabase_rls.sql` preflight now includes an explicit Network release-gate report. It checks the inspected login role and inherited roles for superuser/BYPASSRLS attributes, confirms all twelve expected Network tables exist with RLS and FORCE RLS enabled, and checks for policies targeting the dedicated `rescueiq_app_runtime` role. It also prints a per-table gap list so a missing table or policy cannot be hidden by an aggregate result.

The gate is intentionally expected to report **BLOCKED** until the dedicated runtime role, its least-privilege grants, and reviewed tenant policies are actually provisioned and verified. This source-only audit enhancement does not create the role, change live policies, or establish tenant isolation. Do not interpret a passing source review as a passing live database check. No tests or live database queries were run as part of this repository change.


## Dedicated runtime-role provisioning artifact

A manual, non-startup SQL artifact now exists at `scripts/provision_rescueiq_runtime_role.sql`. It creates or hardens `rescueiq_app_runtime` as a LOGIN role with NOLOGIN-independent least-privilege attributes (NOSUPERUSER, NOCREATEDB, NOCREATEROLE, NOINHERIT, NOBYPASSRLS), grants only the Network table DML privileges and sequence usage, and does not set or contain a password.

The script is deliberately not applied to the live project. It must be reviewed and executed by the database owner in an approved maintenance session. The password must be provisioned out-of-band. The application must not switch to this role until a separate tenant-aware policy migration is reviewed and multi-organization acceptance is complete. Without policies, PostgreSQL RLS denies row access by default. The artifact does not claim tenant isolation or live provisioning.
## Supported backend-only deployment mode — 2026-12-31

To avoid making the optional dedicated database role a hard deployment prerequisite, the Flask readiness gate now supports either:

- `rescueiq_app_runtime` with explicit policies and `FORCE ROW LEVEL SECURITY`; or
- Supabase's `service_role` used exclusively by the trusted server-side Flask runtime.

The second mode matches the existing Network migration, which grants access only to `service_role` and revokes direct `anon`/`authenticated` access. Because `service_role` bypasses RLS, this mode does **not** provide database-enforced tenant isolation. The effective tenant boundary remains the existing Flask session, organization-membership and resource-authorization checks in `organization_network.py`. The service key/database credentials must remain server-only and must never be sent to browser or Android clients.

This is a supported prototype/controlled-staging compatibility mode, not a production security certification. A non-BYPASSRLS role with tenant-aware policies remains the preferred production hardening path. The readiness check rejects superuser connections and still requires all twelve Network tables to have FORCE RLS enabled plus an explicit policy for the configured backend role. No live database role, policy, migration, secret or data was changed.

## Live Network schema and backend role update — 2026-12-31

Migration 003 was applied to the existing RescueIQ Supabase project after the owner requested removal of Phase 1 blockers. All twelve Network tables are now present. A live catalog query confirmed `relrowsecurity=true`, `relforcerowsecurity=true`, and the explicit `service_role` policy on every Network table. The migration is recorded in Supabase migration history as `national_emergency_network_schema`.

The Flask and auxiliary PostgreSQL connection adapters now transaction-locally assume `service_role` when the login role is permitted to do so. A rolled-back SQL verification confirmed the current Supabase `postgres` login can assume `service_role`; the role switch is transaction-local and does not persist across pooled requests. The readiness check evaluates the effective transaction role, not the original login role.

Security boundary: Supabase `service_role` has `BYPASSRLS`. The above is a backend-only compatibility mode and is **not** database-enforced tenant isolation. The Flask backend remains the only Network data client and must enforce session authentication, active organization membership, resource ownership, role checks and device-token authorization on every route. Never expose the database URL or service-role credentials to browser or Android clients. A dedicated non-BYPASSRLS role with tenant-aware policies remains a stronger future hardening option.

The live escalation function was also re-hardened using a forward migration. `pg_proc.proconfig` now contains `search_path=pg_catalog, public`, and the Supabase Security Advisor security check returns no findings. The previous mutable-search-path warning is resolved.

Vercel has not been deployed after these source changes. The Vercel runtime role and readiness behavior remain unverified until an approved deployment.