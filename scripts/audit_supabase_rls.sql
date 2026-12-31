-- Read-only Supabase/PostgreSQL RLS preflight for RescueIQ.
-- Run with the exact Vercel database login role on an approved read-only
-- connection. Do not paste connection strings or secret values into reports.
-- This script does not create roles, grant privileges, alter policies, or write data.

\echo '=== RescueIQ database identity ==='
SELECT current_database() AS database_name,
       session_user AS login_role,
       current_user AS effective_role,
       current_setting('role', true) AS explicit_role,
       current_setting('rescueiq.user_id', true) AS transaction_user_context,
       current_setting('search_path', true) AS effective_search_path;

\echo '=== Effective login-role security attributes ==='
SELECT r.rolname,
       r.rolcanlogin,
       r.rolsuper,
       r.rolbypassrls,
       r.rolcreaterole,
       r.rolcreatedb,
       r.rolinherit
FROM pg_catalog.pg_roles AS r
WHERE r.rolname IN (session_user, current_user)
ORDER BY r.rolname;

\echo '=== Roles inherited by the login role ==='
WITH RECURSIVE inherited_roles(role_oid, depth, path) AS (
    SELECT membership.roleid,
           1,
           ARRAY[membership.member, membership.roleid]
    FROM pg_catalog.pg_auth_members AS membership
    JOIN pg_catalog.pg_roles AS member
      ON member.oid = membership.member
    WHERE member.rolname = session_user
    UNION ALL
    SELECT membership.roleid,
           inherited.depth + 1,
           inherited.path || membership.roleid
    FROM inherited_roles AS inherited
    JOIN pg_catalog.pg_auth_members AS membership
      ON membership.member = inherited.role_oid
    WHERE NOT membership.roleid = ANY(inherited.path)
)
SELECT DISTINCT parent.rolname AS inherited_role,
       parent.rolbypassrls AS inherited_role_bypasses_rls,
       parent.rolsuper AS inherited_role_is_superuser,
       MIN(inherited.depth) AS membership_depth
FROM inherited_roles AS inherited
JOIN pg_catalog.pg_roles AS parent ON parent.oid = inherited.role_oid
GROUP BY parent.rolname, parent.rolbypassrls, parent.rolsuper
ORDER BY parent.rolname;

\echo '=== Public table RLS and effective privileges ==='
SELECT n.nspname AS schema_name,
       c.relname AS table_name,
       c.relrowsecurity AS rls_enabled,
       c.relforcerowsecurity AS force_rls,
       has_table_privilege(session_user, c.oid, 'SELECT') AS can_select,
       has_table_privilege(session_user, c.oid, 'INSERT') AS can_insert,
       has_table_privilege(session_user, c.oid, 'UPDATE') AS can_update,
       has_table_privilege(session_user, c.oid, 'DELETE') AS can_delete
FROM pg_catalog.pg_class AS c
JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
ORDER BY c.relname;

\echo '=== Public RLS policies (including permissive/restrictive mode) ==='
SELECT schemaname,
       tablename,
       policyname,
       permissive,
       roles,
       cmd,
       qual,
       with_check
FROM pg_catalog.pg_policies
WHERE schemaname = 'public'
ORDER BY tablename, policyname;

\echo '=== Sensitive function search_path settings ==='
SELECT n.nspname AS schema_name,
       p.proname AS function_name,
       pg_catalog.pg_get_function_identity_arguments(p.oid) AS arguments,
       p.prosecdef AS security_definer,
       p.proconfig
FROM pg_catalog.pg_proc AS p
JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace
WHERE n.nspname = 'public'
  AND (p.proname LIKE 'rescueiq_%'
       OR p.proname LIKE '%evidence%'
       OR p.proname LIKE '%organization%')
ORDER BY p.proname;

\echo '=== Sequence privileges for the login role ==='
SELECT n.nspname AS schema_name,
       c.relname AS sequence_name,
       has_sequence_privilege(session_user, c.oid, 'USAGE') AS can_use,
       has_sequence_privilege(session_user, c.oid, 'SELECT') AS can_select,
       has_sequence_privilege(session_user, c.oid, 'UPDATE') AS can_update
FROM pg_catalog.pg_class AS c
JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'S'
ORDER BY c.relname;

\echo '=== End of read-only preflight ==='

\\echo '=== National Emergency Network tenant-isolation release gate ==='
WITH RECURSIVE inherited_roles(role_oid, path) AS (
    SELECT membership.roleid,
           ARRAY[membership.member, membership.roleid]
    FROM pg_catalog.pg_auth_members AS membership
    JOIN pg_catalog.pg_roles AS member
      ON member.oid = membership.member
    WHERE member.rolname = session_user
    UNION ALL
    SELECT membership.roleid,
           inherited.path || membership.roleid
    FROM inherited_roles AS inherited
    JOIN pg_catalog.pg_auth_members AS membership
      ON membership.member = inherited.role_oid
    WHERE NOT membership.roleid = ANY(inherited.path)
),
effective_role_flags AS (
    SELECT r.rolname, r.rolsuper, r.rolbypassrls
    FROM pg_catalog.pg_roles AS r
    WHERE r.rolname = session_user
    UNION ALL
    SELECT r.rolname, r.rolsuper, r.rolbypassrls
    FROM inherited_roles AS inherited
    JOIN pg_catalog.pg_roles AS r ON r.oid = inherited.role_oid
),
expected_tables(table_name) AS (
    VALUES
        ('organizations'),
        ('organization_members'),
        ('organization_invitations'),
        ('organization_units'),
        ('dispatch_requests'),
        ('vehicle_location_history'),
        ('organization_unit_devices'),
        ('organization_device_telemetry_receipts'),
        ('network_conversations'),
        ('network_messages'),
        ('organization_conversation_reads'),
        ('organization_evidence')
),
table_gate AS (
    SELECT expected.table_name,
           relation.oid IS NOT NULL AS table_exists,
           COALESCE(relation.relrowsecurity, false) AS rls_enabled,
           COALESCE(relation.relforcerowsecurity, false) AS force_rls,
           EXISTS (
               SELECT 1
               FROM pg_catalog.pg_policies AS policy
               WHERE policy.schemaname = 'public'
                 AND policy.tablename = expected.table_name
                 AND 'rescueiq_app_runtime' = ANY(policy.roles)
           ) AS runtime_role_policy_present
    FROM expected_tables AS expected
    LEFT JOIN pg_catalog.pg_class AS relation
      ON relation.relnamespace = 'public'::regnamespace
     AND relation.relname = expected.table_name
     AND relation.relkind IN ('r', 'p')
),
role_gate AS (
    SELECT
        NOT COALESCE(bool_or(rolsuper OR rolbypassrls), true) AS login_and_inherited_roles_do_not_bypass_rls,
        count(*) AS inspected_role_count
    FROM effective_role_flags
),
network_gate AS (
    SELECT
        count(*) AS expected_table_count,
        count(*) FILTER (WHERE table_exists) AS existing_table_count,
        count(*) FILTER (WHERE table_exists AND rls_enabled) AS rls_enabled_count,
        count(*) FILTER (WHERE table_exists AND force_rls) AS force_rls_count,
        count(*) FILTER (WHERE table_exists AND runtime_role_policy_present) AS runtime_policy_count
    FROM table_gate
)
SELECT session_user AS inspected_login_role,
       role_gate.inspected_role_count,
       role_gate.login_and_inherited_roles_do_not_bypass_rls,
       network_gate.expected_table_count,
       network_gate.existing_table_count,
       network_gate.rls_enabled_count,
       network_gate.force_rls_count,
       network_gate.runtime_policy_count,
       CASE
           WHEN role_gate.login_and_inherited_roles_do_not_bypass_rls
            AND network_gate.existing_table_count = network_gate.expected_table_count
            AND network_gate.rls_enabled_count = network_gate.expected_table_count
            AND network_gate.force_rls_count = network_gate.expected_table_count
            AND network_gate.runtime_policy_count = network_gate.expected_table_count
           THEN 'PASS — database role and Network policy prerequisites are present'
           ELSE 'BLOCKED — do not claim tenant-isolated production readiness'
       END AS tenant_isolation_release_gate
FROM role_gate CROSS JOIN network_gate;

\\echo '=== Per-table Network policy gaps ==='
WITH expected_tables(table_name) AS (
    VALUES
        ('organizations'),
        ('organization_members'),
        ('organization_invitations'),
        ('organization_units'),
        ('dispatch_requests'),
        ('vehicle_location_history'),
        ('organization_unit_devices'),
        ('organization_device_telemetry_receipts'),
        ('network_conversations'),
        ('network_messages'),
        ('organization_conversation_reads'),
        ('organization_evidence')
)
SELECT expected.table_name,
       relation.oid IS NOT NULL AS table_exists,
       COALESCE(relation.relrowsecurity, false) AS rls_enabled,
       COALESCE(relation.relforcerowsecurity, false) AS force_rls,
       EXISTS (
           SELECT 1
           FROM pg_catalog.pg_policies AS policy
           WHERE policy.schemaname = 'public'
             AND policy.tablename = expected.table_name
             AND 'rescueiq_app_runtime' = ANY(policy.roles)
       ) AS rescueiq_app_runtime_policy_present
FROM expected_tables AS expected
LEFT JOIN pg_catalog.pg_class AS relation
  ON relation.relnamespace = 'public'::regnamespace
 AND relation.relname = expected.table_name
 AND relation.relkind IN ('r', 'p')
ORDER BY expected.table_name;

\\echo '=== End of tenant-isolation release gate ==='
