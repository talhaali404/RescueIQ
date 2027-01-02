BEGIN;

-- Admin dashboard reads: grant SELECT only, then enforce the existing signed
-- session identity and platform-admin role through RLS.
GRANT SELECT ON TABLE public.incidents TO rescueiq_app_runtime;
DROP POLICY IF EXISTS rescueiq_runtime_incident_read ON public.incidents;
CREATE POLICY rescueiq_runtime_incident_read
    ON public.incidents FOR SELECT TO rescueiq_app_runtime
    USING (
        reporter_id = rescueiq_private.current_user_id()
        OR rescueiq_private.is_platform_admin()
    );

GRANT SELECT ON TABLE public.response_teams TO rescueiq_app_runtime;
DROP POLICY IF EXISTS rescueiq_runtime_response_team_read ON public.response_teams;
CREATE POLICY rescueiq_runtime_response_team_read
    ON public.response_teams FOR SELECT TO rescueiq_app_runtime
    USING (rescueiq_private.is_platform_admin());

GRANT SELECT ON TABLE public.audit_events TO rescueiq_app_runtime;
DROP POLICY IF EXISTS rescueiq_runtime_audit_admin_read ON public.audit_events;
CREATE POLICY rescueiq_runtime_audit_admin_read
    ON public.audit_events FOR SELECT TO rescueiq_app_runtime
    USING (rescueiq_private.is_platform_admin());

-- Admin dashboard displays the administrator list; ordinary accounts retain
-- only their existing self-select access.
DROP POLICY IF EXISTS rescueiq_runtime_user_admin_select ON public.users;
CREATE POLICY rescueiq_runtime_user_admin_select
    ON public.users FOR SELECT TO rescueiq_app_runtime
    USING (rescueiq_private.is_platform_admin());

-- Per-user dashboard settings use a user-specific key suffix.
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.app_settings TO rescueiq_app_runtime;
DROP POLICY IF EXISTS rescueiq_runtime_app_settings_self_access ON public.app_settings;
CREATE POLICY rescueiq_runtime_app_settings_self_access
    ON public.app_settings FOR ALL TO rescueiq_app_runtime
    USING (
        setting_key LIKE '%:' || rescueiq_private.current_user_id()::TEXT
    )
    WITH CHECK (
        setting_key LIKE '%:' || rescueiq_private.current_user_id()::TEXT
    );

-- Notification reads and actions are restricted to the owning account.
GRANT SELECT, UPDATE, DELETE ON TABLE public.notifications TO rescueiq_app_runtime;
DROP POLICY IF EXISTS rescueiq_runtime_notifications_self_access ON public.notifications;
CREATE POLICY rescueiq_runtime_notifications_self_access
    ON public.notifications FOR ALL TO rescueiq_app_runtime
    USING (user_id = rescueiq_private.current_user_id())
    WITH CHECK (user_id = rescueiq_private.current_user_id());

COMMIT;
