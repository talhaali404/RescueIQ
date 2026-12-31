-- Forward repair for the live Supabase function whose previous migrations
-- were recorded but whose catalog still showed a mutable search_path.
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
