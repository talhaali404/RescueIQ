BEGIN;

-- Dedicated server runtime: unlike service_role, this role does not bypass RLS.
DO $role$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'rescueiq_app_runtime') THEN
        CREATE ROLE rescueiq_app_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
    END IF;
END
$role$;
ALTER ROLE rescueiq_app_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;

-- The migration executor is the only login granted membership. The application
-- switches to this role transaction-locally; no browser receives DB credentials.
DO $grant_runtime$
BEGIN
    EXECUTE format('GRANT rescueiq_app_runtime TO %I', session_user);
END
$grant_runtime$;

GRANT USAGE ON SCHEMA public TO rescueiq_app_runtime;

-- Grant data access only to tables protected by the policies below. Do not
-- grant schema-wide privileges: unrelated legacy tables (users, incidents,
-- reset tokens, audit records, etc.) must remain inaccessible to this role.
DO $runtime_grants$
DECLARE
    t TEXT;
    sequence_name TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'butterfly_runs','drone_missions','rescue_drones','simulated_victims',
        'organizations','organization_members','organization_invitations',
        'organization_units','dispatch_requests','vehicle_location_history',
        'organization_unit_devices','organization_device_telemetry_receipts',
        'network_conversations','network_messages',
        'organization_conversation_reads','organization_evidence'
    ] LOOP
        EXECUTE format(
            'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.%I TO rescueiq_app_runtime',
            t
        );
        sequence_name := pg_catalog.pg_get_serial_sequence(
            format('public.%I', t), 'id'
        );
        IF sequence_name IS NOT NULL THEN
            EXECUTE format(
                'GRANT USAGE, SELECT ON SEQUENCE %s TO rescueiq_app_runtime',
                sequence_name
            );
        END IF;
    END LOOP;
END
$runtime_grants$;

CREATE SCHEMA IF NOT EXISTS rescueiq_private;
REVOKE ALL ON SCHEMA rescueiq_private FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA rescueiq_private TO rescueiq_app_runtime;

CREATE OR REPLACE FUNCTION rescueiq_private.current_user_id()
RETURNS BIGINT LANGUAGE sql STABLE SET search_path = pg_catalog
AS $fn$
    SELECT CASE
        WHEN current_setting('rescueiq.user_id', true) ~ '^[1-9][0-9]{0,18}$'
        THEN current_setting('rescueiq.user_id', true)::BIGINT
        ELSE NULL
    END
$fn$;

CREATE OR REPLACE FUNCTION rescueiq_private.is_platform_admin()
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT EXISTS (
        SELECT 1 FROM public.users u
        WHERE u.id = rescueiq_private.current_user_id()
          AND lower(u.role) = 'admin'
    )
$fn$;

CREATE OR REPLACE FUNCTION rescueiq_private.has_org_access(target_org BIGINT)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT rescueiq_private.is_platform_admin() OR EXISTS (
        SELECT 1 FROM public.organization_members m
        JOIN public.organizations o ON o.id = m.organization_id
        WHERE m.organization_id = target_org
          AND m.user_id = rescueiq_private.current_user_id()
          AND (
              (m.status = 'ACTIVE' AND o.status = 'ACTIVE')
              OR (m.status = 'PENDING' AND m.member_role = 'OWNER' AND o.status = 'PENDING')
              OR (m.status = 'SUSPENDED' AND o.status = 'SUSPENDED'
                  AND m.organization_suspension_restore = 1)
          )
    )
$fn$;

CREATE OR REPLACE FUNCTION rescueiq_private.has_org_role(target_org BIGINT, allowed_roles TEXT[])
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT rescueiq_private.is_platform_admin() OR EXISTS (
        SELECT 1 FROM public.organization_members m
        JOIN public.organizations o ON o.id = m.organization_id
        WHERE m.organization_id = target_org
          AND m.user_id = rescueiq_private.current_user_id()
          AND m.member_role = ANY(allowed_roles)
          AND (
              (m.status = 'ACTIVE' AND o.status = 'ACTIVE')
              OR (m.status = 'SUSPENDED' AND o.status = 'SUSPENDED'
                  AND m.organization_suspension_restore = 1)
          )
    )
$fn$;

CREATE OR REPLACE FUNCTION rescueiq_private.can_claim_owner_membership(target_org BIGINT)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT EXISTS (
        SELECT 1 FROM public.organizations o
        WHERE o.id = target_org
          AND o.created_by = rescueiq_private.current_user_id()
          AND o.status = 'PENDING'
    )
$fn$;

CREATE OR REPLACE FUNCTION rescueiq_private.can_accept_org_invitation(target_org BIGINT)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT EXISTS (
        SELECT 1 FROM public.organization_invitations i
        JOIN public.users u ON lower(u.email) = lower(i.invited_email)
        WHERE i.organization_id = target_org
          AND u.id = rescueiq_private.current_user_id()
          AND i.accepted_at IS NULL
          AND i.revoked_at IS NULL
          AND i.expires_at > to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS')
    )
$fn$;

CREATE OR REPLACE FUNCTION rescueiq_private.has_device_token(target_device BIGINT DEFAULT NULL)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT EXISTS (
        SELECT 1 FROM public.organization_unit_devices d
        JOIN public.organization_units u ON u.id = d.unit_id
        JOIN public.organizations o ON o.id = u.organization_id
        WHERE (target_device IS NULL OR d.id = target_device)
          AND d.token_hash = NULLIF(current_setting('rescueiq.device_token_hash', true), '')
          AND d.status = 'ACTIVE' AND d.revoked_at IS NULL
          AND o.status = 'ACTIVE'
    )
$fn$;

CREATE OR REPLACE FUNCTION rescueiq_private.has_unit_device_token(target_unit BIGINT, target_org BIGINT DEFAULT NULL)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT EXISTS (
        SELECT 1 FROM public.organization_unit_devices d
        JOIN public.organization_units u ON u.id = d.unit_id
        JOIN public.organizations o ON o.id = u.organization_id
        WHERE d.unit_id = target_unit
          AND (target_org IS NULL OR u.organization_id = target_org)
          AND d.token_hash = NULLIF(current_setting('rescueiq.device_token_hash', true), '')
          AND d.status = 'ACTIVE' AND d.revoked_at IS NULL
          AND o.status = 'ACTIVE'
    )
$fn$;

CREATE OR REPLACE FUNCTION rescueiq_private.has_conversation_access(target_conversation BIGINT)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT EXISTS (
        SELECT 1 FROM public.network_conversations c
        WHERE c.id = target_conversation
          AND rescueiq_private.has_org_access(c.organization_id)
    )
$fn$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA rescueiq_private FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA rescueiq_private TO rescueiq_app_runtime;

DO $enable$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'butterfly_runs','drone_missions','rescue_drones','simulated_victims',
        'organizations','organization_members','organization_invitations',
        'organization_units','dispatch_requests','vehicle_location_history',
        'organization_unit_devices','organization_device_telemetry_receipts',
        'network_conversations','network_messages',
        'organization_conversation_reads','organization_evidence'
    ] LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', t);
    END LOOP;
END
$enable$;

DROP POLICY IF EXISTS rescueiq_runtime_org_select ON public.organizations;
CREATE POLICY rescueiq_runtime_org_select ON public.organizations FOR SELECT TO rescueiq_app_runtime
USING (
    rescueiq_private.has_org_access(id)
    OR rescueiq_private.can_accept_org_invitation(id)
    OR EXISTS (
        SELECT 1 FROM public.organization_units u
        WHERE u.organization_id = id
          AND rescueiq_private.has_unit_device_token(u.id, id)
    )
);
DROP POLICY IF EXISTS rescueiq_runtime_org_insert ON public.organizations;
CREATE POLICY rescueiq_runtime_org_insert ON public.organizations FOR INSERT TO rescueiq_app_runtime
WITH CHECK (created_by = rescueiq_private.current_user_id() OR rescueiq_private.is_platform_admin());
DROP POLICY IF EXISTS rescueiq_runtime_org_update ON public.organizations;
CREATE POLICY rescueiq_runtime_org_update ON public.organizations FOR UPDATE TO rescueiq_app_runtime
USING (
    rescueiq_private.has_org_role(id, ARRAY['OWNER','ADMIN'])
    OR rescueiq_private.can_accept_org_invitation(id)
    OR EXISTS (
        SELECT 1 FROM public.organization_units u
        WHERE u.organization_id = id
          AND rescueiq_private.has_unit_device_token(u.id, id)
    )
)
WITH CHECK (
    rescueiq_private.has_org_role(id, ARRAY['OWNER','ADMIN'])
    OR rescueiq_private.can_accept_org_invitation(id)
    OR EXISTS (
        SELECT 1 FROM public.organization_units u
        WHERE u.organization_id = id
          AND rescueiq_private.has_unit_device_token(u.id, id)
    )
);

DROP POLICY IF EXISTS rescueiq_runtime_member_select ON public.organization_members;
CREATE POLICY rescueiq_runtime_member_select ON public.organization_members FOR SELECT TO rescueiq_app_runtime
USING (user_id = rescueiq_private.current_user_id()
    OR rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN']));
DROP POLICY IF EXISTS rescueiq_runtime_member_insert ON public.organization_members;
CREATE POLICY rescueiq_runtime_member_insert ON public.organization_members FOR INSERT TO rescueiq_app_runtime
WITH CHECK (
    rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN'])
    OR (user_id = rescueiq_private.current_user_id()
        AND member_role = 'OWNER'
        AND rescueiq_private.can_claim_owner_membership(organization_id))
    OR (user_id = rescueiq_private.current_user_id()
        AND rescueiq_private.can_accept_org_invitation(organization_id))
);
DROP POLICY IF EXISTS rescueiq_runtime_member_update ON public.organization_members;
CREATE POLICY rescueiq_runtime_member_update ON public.organization_members FOR UPDATE TO rescueiq_app_runtime
USING (
    rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN'])
    OR (user_id = rescueiq_private.current_user_id()
        AND rescueiq_private.can_accept_org_invitation(organization_id))
)
WITH CHECK (
    rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN'])
    OR (user_id = rescueiq_private.current_user_id()
        AND rescueiq_private.can_accept_org_invitation(organization_id))
);
DROP POLICY IF EXISTS rescueiq_runtime_member_delete ON public.organization_members;
CREATE POLICY rescueiq_runtime_member_delete ON public.organization_members FOR DELETE TO rescueiq_app_runtime
USING (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN']));

DROP POLICY IF EXISTS rescueiq_runtime_invitation_select ON public.organization_invitations;
CREATE POLICY rescueiq_runtime_invitation_select ON public.organization_invitations FOR SELECT TO rescueiq_app_runtime
USING (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN'])
    OR rescueiq_private.can_accept_org_invitation(organization_id));
DROP POLICY IF EXISTS rescueiq_runtime_invitation_insert ON public.organization_invitations;
CREATE POLICY rescueiq_runtime_invitation_insert ON public.organization_invitations FOR INSERT TO rescueiq_app_runtime
WITH CHECK (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN']));
DROP POLICY IF EXISTS rescueiq_runtime_invitation_update ON public.organization_invitations;
CREATE POLICY rescueiq_runtime_invitation_update ON public.organization_invitations FOR UPDATE TO rescueiq_app_runtime
USING (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN'])
    OR rescueiq_private.can_accept_org_invitation(organization_id))
WITH CHECK (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN'])
    OR (accepted_by = rescueiq_private.current_user_id() AND accepted_at IS NOT NULL));
DROP POLICY IF EXISTS rescueiq_runtime_invitation_delete ON public.organization_invitations;
CREATE POLICY rescueiq_runtime_invitation_delete ON public.organization_invitations FOR DELETE TO rescueiq_app_runtime
USING (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN']));

DROP POLICY IF EXISTS rescueiq_runtime_unit_select ON public.organization_units;
CREATE POLICY rescueiq_runtime_unit_select ON public.organization_units FOR SELECT TO rescueiq_app_runtime
USING (rescueiq_private.has_org_access(organization_id)
    OR rescueiq_private.has_unit_device_token(id, organization_id));
DROP POLICY IF EXISTS rescueiq_runtime_unit_write ON public.organization_units;
CREATE POLICY rescueiq_runtime_unit_write ON public.organization_units FOR ALL TO rescueiq_app_runtime
USING (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN','DISPATCHER'])
    OR rescueiq_private.has_unit_device_token(id, organization_id))
WITH CHECK (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN','DISPATCHER'])
    OR rescueiq_private.has_unit_device_token(id, organization_id));

DROP POLICY IF EXISTS rescueiq_runtime_dispatch_select ON public.dispatch_requests;
CREATE POLICY rescueiq_runtime_dispatch_select ON public.dispatch_requests FOR SELECT TO rescueiq_app_runtime
USING (rescueiq_private.has_org_access(organization_id));
DROP POLICY IF EXISTS rescueiq_runtime_dispatch_insert ON public.dispatch_requests;
CREATE POLICY rescueiq_runtime_dispatch_insert ON public.dispatch_requests FOR INSERT TO rescueiq_app_runtime
WITH CHECK (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN','DISPATCHER']));
DROP POLICY IF EXISTS rescueiq_runtime_dispatch_update ON public.dispatch_requests;
CREATE POLICY rescueiq_runtime_dispatch_update ON public.dispatch_requests FOR UPDATE TO rescueiq_app_runtime
USING (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN','DISPATCHER']))
WITH CHECK (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN','DISPATCHER']));

DROP POLICY IF EXISTS rescueiq_runtime_location_select ON public.vehicle_location_history;
CREATE POLICY rescueiq_runtime_location_select ON public.vehicle_location_history FOR SELECT TO rescueiq_app_runtime
USING (
    EXISTS (SELECT 1 FROM public.organization_units u
            WHERE u.id = unit_id AND rescueiq_private.has_org_access(u.organization_id))
    OR rescueiq_private.has_unit_device_token(unit_id)
);
DROP POLICY IF EXISTS rescueiq_runtime_location_insert ON public.vehicle_location_history;
CREATE POLICY rescueiq_runtime_location_insert ON public.vehicle_location_history FOR INSERT TO rescueiq_app_runtime
WITH CHECK (
    EXISTS (SELECT 1 FROM public.organization_units u
            WHERE u.id = unit_id AND rescueiq_private.has_org_role(u.organization_id, ARRAY['OWNER','ADMIN','DISPATCHER']))
    OR rescueiq_private.has_unit_device_token(unit_id)
);
DROP POLICY IF EXISTS rescueiq_runtime_location_delete ON public.vehicle_location_history;
CREATE POLICY rescueiq_runtime_location_delete ON public.vehicle_location_history FOR DELETE TO rescueiq_app_runtime
USING (
    EXISTS (SELECT 1 FROM public.organization_units u
            WHERE u.id = unit_id AND rescueiq_private.has_org_role(u.organization_id, ARRAY['OWNER','ADMIN','DISPATCHER']))
    OR rescueiq_private.has_unit_device_token(unit_id)
);

DROP POLICY IF EXISTS rescueiq_runtime_device_select ON public.organization_unit_devices;
CREATE POLICY rescueiq_runtime_device_select ON public.organization_unit_devices FOR SELECT TO rescueiq_app_runtime
USING (rescueiq_private.has_device_token(id)
    OR EXISTS (SELECT 1 FROM public.organization_units u
               WHERE u.id = unit_id AND rescueiq_private.has_org_role(u.organization_id, ARRAY['OWNER','ADMIN','DISPATCHER'])));
DROP POLICY IF EXISTS rescueiq_runtime_device_update ON public.organization_unit_devices;
CREATE POLICY rescueiq_runtime_device_update ON public.organization_unit_devices FOR UPDATE TO rescueiq_app_runtime
USING (rescueiq_private.has_device_token(id)
    OR EXISTS (SELECT 1 FROM public.organization_units u
               WHERE u.id = unit_id AND rescueiq_private.has_org_role(u.organization_id, ARRAY['OWNER','ADMIN','DISPATCHER'])))
WITH CHECK (rescueiq_private.has_device_token(id)
    OR EXISTS (SELECT 1 FROM public.organization_units u
               WHERE u.id = unit_id AND rescueiq_private.has_org_role(u.organization_id, ARRAY['OWNER','ADMIN','DISPATCHER'])));

DROP POLICY IF EXISTS rescueiq_runtime_receipt_access ON public.organization_device_telemetry_receipts;
CREATE POLICY rescueiq_runtime_receipt_access ON public.organization_device_telemetry_receipts FOR ALL TO rescueiq_app_runtime
USING (rescueiq_private.has_device_token(device_id))
WITH CHECK (rescueiq_private.has_device_token(device_id));

DROP POLICY IF EXISTS rescueiq_runtime_conversation_access ON public.network_conversations;
CREATE POLICY rescueiq_runtime_conversation_access ON public.network_conversations FOR ALL TO rescueiq_app_runtime
USING (rescueiq_private.has_org_access(organization_id))
WITH CHECK (rescueiq_private.has_org_access(organization_id));

DROP POLICY IF EXISTS rescueiq_runtime_message_select ON public.network_messages;
CREATE POLICY rescueiq_runtime_message_select ON public.network_messages FOR SELECT TO rescueiq_app_runtime
USING (rescueiq_private.has_conversation_access(conversation_id));
DROP POLICY IF EXISTS rescueiq_runtime_message_insert ON public.network_messages;
CREATE POLICY rescueiq_runtime_message_insert ON public.network_messages FOR INSERT TO rescueiq_app_runtime
WITH CHECK (sender_user_id = rescueiq_private.current_user_id()
    AND rescueiq_private.has_conversation_access(conversation_id));

DROP POLICY IF EXISTS rescueiq_runtime_read_access ON public.organization_conversation_reads;
CREATE POLICY rescueiq_runtime_read_access ON public.organization_conversation_reads FOR ALL TO rescueiq_app_runtime
USING (user_id = rescueiq_private.current_user_id()
    AND rescueiq_private.has_conversation_access(conversation_id))
WITH CHECK (user_id = rescueiq_private.current_user_id()
    AND rescueiq_private.has_conversation_access(conversation_id));

DROP POLICY IF EXISTS rescueiq_runtime_evidence_select ON public.organization_evidence;
CREATE POLICY rescueiq_runtime_evidence_select ON public.organization_evidence FOR SELECT TO rescueiq_app_runtime
USING (rescueiq_private.has_org_access(organization_id));
DROP POLICY IF EXISTS rescueiq_runtime_evidence_insert ON public.organization_evidence;
CREATE POLICY rescueiq_runtime_evidence_insert ON public.organization_evidence FOR INSERT TO rescueiq_app_runtime
WITH CHECK (uploaded_by = rescueiq_private.current_user_id()
    AND rescueiq_private.has_org_access(organization_id));
DROP POLICY IF EXISTS rescueiq_runtime_evidence_update ON public.organization_evidence;
CREATE POLICY rescueiq_runtime_evidence_update ON public.organization_evidence FOR UPDATE TO rescueiq_app_runtime
USING (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN']))
WITH CHECK (rescueiq_private.has_org_role(organization_id, ARRAY['OWNER','ADMIN']));

DO $simulation$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['butterfly_runs','drone_missions','rescue_drones','simulated_victims'] LOOP
        EXECUTE format('DROP POLICY IF EXISTS rescueiq_runtime_simulation_access ON public.%I', t);
        EXECUTE format(
            'CREATE POLICY rescueiq_runtime_simulation_access ON public.%I FOR ALL TO rescueiq_app_runtime USING (rescueiq_private.current_user_id() IS NOT NULL OR rescueiq_private.is_platform_admin()) WITH CHECK (rescueiq_private.current_user_id() IS NOT NULL OR rescueiq_private.is_platform_admin())',
            t
        );
    END LOOP;
END
$simulation$;

COMMIT;
