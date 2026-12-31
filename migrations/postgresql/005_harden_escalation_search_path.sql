-- Harden the existing escalation routine against search_path changes.
-- The function is not SECURITY DEFINER and already schema-qualifies application
-- tables; pinning the path removes mutable resolution of unqualified functions/types.

ALTER FUNCTION public.rescueiq_process_escalations()
    SET search_path = pg_catalog, public;
