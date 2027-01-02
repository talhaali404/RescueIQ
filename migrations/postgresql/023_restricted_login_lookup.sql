BEGIN;

-- Login must look up an account before an authenticated user identity exists.
-- Keep the users table inaccessible to the tenant runtime role and expose only
-- the minimum fields required by the existing password/MFA login flow.
CREATE OR REPLACE FUNCTION rescueiq_private.find_user_for_login(target_email TEXT)
RETURNS TABLE (
    id BIGINT,
    name TEXT,
    email TEXT,
    password TEXT,
    role TEXT,
    totp_enabled INTEGER,
    session_version INTEGER
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
    SELECT u.id, u.name, u.email, u.password, u.role,
           u.totp_enabled, u.session_version
    FROM public.users AS u
    WHERE u.email = lower(btrim(target_email))
    LIMIT 1
$function$;

REVOKE ALL ON FUNCTION rescueiq_private.find_user_for_login(TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION rescueiq_private.find_user_for_login(TEXT)
    TO rescueiq_app_runtime;

COMMIT;
