-- Reassert the pinned search_path for the escalation routine.
-- Migration 005 is recorded as applied, but the live catalog audit on 2026-12-31
-- still reported proconfig IS NULL. This forward migration reapplies the setting
-- and fails visibly if PostgreSQL does not persist it.
ALTER FUNCTION public.rescueiq_process_escalations()
    SET search_path = pg_catalog, public;

DO $verify$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_catalog.pg_proc AS p
        JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
          AND p.proname = 'rescueiq_process_escalations'
          AND p.proconfig @> ARRAY['search_path=pg_catalog, public']::text[]
    ) THEN
        RAISE EXCEPTION 'rescueiq_process_escalations search_path was not pinned';
    END IF;
END;
$verify$;
