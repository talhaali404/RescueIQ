BEGIN;

-- Permit the tenant runtime to append security audit records only for the
-- signed-in account. It receives no read/update/delete access to audit_events.
GRANT INSERT ON TABLE public.audit_events TO rescueiq_app_runtime;

DROP POLICY IF EXISTS rescueiq_runtime_audit_self_insert ON public.audit_events;
CREATE POLICY rescueiq_runtime_audit_self_insert
    ON public.audit_events
    FOR INSERT
    TO rescueiq_app_runtime
    WITH CHECK (
        actor_user_id = rescueiq_private.current_user_id()
    );

COMMIT;
