-- RescueIQ dedicated PostgreSQL application runtime role.
-- REVIEW / MANUAL EXECUTION ONLY. This file is not run by application startup.
-- Run as the Supabase database owner in an approved maintenance session.
--
-- This provisions a non-privileged LOGIN role but deliberately does not set a
-- password. Set its password out-of-band in the Supabase dashboard/secret
-- manager, then configure RESCUEIQ_DATABASE_URL to connect directly as
-- rescueiq_app_runtime. Never put credentials in this file or Git.
--
-- IMPORTANT: RLS is default-deny. Do not switch Vercel to this role until a
-- separately reviewed policy migration has been applied and multi-tenant
-- acceptance is complete. Migration 003 currently creates service_role-only
-- policies; this script does not create or imply tenant isolation.

BEGIN;

DO $role$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_roles
        WHERE rolname = 'rescueiq_app_runtime'
    ) THEN
        CREATE ROLE rescueiq_app_runtime
            LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOINHERIT
            NOREPLICATION
            NOBYPASSRLS;
    ELSE
        ALTER ROLE rescueiq_app_runtime
            LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOINHERIT
            NOREPLICATION
            NOBYPASSRLS;
    END IF;
END
$role$;

GRANT USAGE ON SCHEMA public TO rescueiq_app_runtime;

-- Explicit table grants are bounded to the National Emergency Network.
-- RLS remains the row-level authorization boundary; without a matching
-- permissive policy these grants alone provide no row access.
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
    public.organizations,
    public.organization_members,
    public.organization_invitations,
    public.organization_units,
    public.dispatch_requests,
    public.vehicle_location_history,
    public.organization_unit_devices,
    public.organization_device_telemetry_receipts,
    public.network_conversations,
    public.network_messages,
    public.organization_conversation_reads,
    public.organization_evidence
TO rescueiq_app_runtime;

-- Grant sequence access only to identity sequences owned by the 12
-- Network tables. Never grant access to unrelated RescueIQ sequences.
DO $network_sequences$
DECLARE
    table_name TEXT;
    sequence_name TEXT;
    network_tables TEXT[] := ARRAY[
        'organizations',
        'organization_members',
        'organization_invitations',
        'organization_units',
        'dispatch_requests',
        'vehicle_location_history',
        'organization_unit_devices',
        'organization_device_telemetry_receipts',
        'network_conversations',
        'network_messages',
        'organization_conversation_reads',
        'organization_evidence'
    ];
BEGIN
    FOREACH table_name IN ARRAY network_tables LOOP
        sequence_name := pg_catalog.pg_get_serial_sequence(
            pg_catalog.format('public.%I', table_name), 'id'
        );
        IF sequence_name IS NOT NULL THEN
            EXECUTE pg_catalog.format(
                'GRANT USAGE, SELECT ON SEQUENCE %s TO rescueiq_app_runtime',
                sequence_name::regclass
            );
        END IF;
    END LOOP;
END;
$network_sequences$;

COMMIT;

-- Verify the role before separately designing/applying tenant policies.
SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole,
       rolinherit, rolreplication, rolbypassrls
FROM pg_catalog.pg_roles
WHERE rolname = 'rescueiq_app_runtime';

-- Expected: LOGIN=true; all privilege/bypass flags=false; INHERIT=false.
-- Do not grant this role membership in postgres, service_role, or any role
-- with BYPASSRLS. The application readiness gate also rejects inherited
-- privileged roles and requires explicit policies on all 12 Network tables.
