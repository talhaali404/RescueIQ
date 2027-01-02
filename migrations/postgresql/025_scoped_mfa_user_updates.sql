BEGIN;

-- MFA changes are limited to the signed-in account. Column-level privileges
-- prevent the runtime role from changing passwords, roles, email addresses,
-- or unrelated account fields.
GRANT UPDATE (
    totp_secret,
    totp_pending_secret,
    totp_enabled,
    totp_last_counter,
    recovery_codes,
    session_version
) ON TABLE public.users TO rescueiq_app_runtime;

DROP POLICY IF EXISTS rescueiq_runtime_user_self_update ON public.users;
CREATE POLICY rescueiq_runtime_user_self_update
    ON public.users
    FOR UPDATE
    TO rescueiq_app_runtime
    USING (id = rescueiq_private.current_user_id())
    WITH CHECK (id = rescueiq_private.current_user_id());

COMMIT;
