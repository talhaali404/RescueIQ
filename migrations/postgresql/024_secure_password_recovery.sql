BEGIN;

-- Password recovery is unauthenticated, so it must not query or mutate the
-- users/token tables directly under the tenant-scoped runtime role.
CREATE OR REPLACE FUNCTION rescueiq_private.issue_password_reset_token(
    target_email TEXT,
    target_token_hash TEXT,
    target_expires_at TEXT,
    target_created_at TEXT
)
RETURNS TABLE (recipient_email TEXT, issued_token_id BIGINT)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    account_id BIGINT;
    account_email TEXT;
BEGIN
    SELECT u.id, u.email
      INTO account_id, account_email
      FROM public.users AS u
     WHERE lower(u.email) = lower(btrim(target_email))
     LIMIT 1;

    IF account_id IS NULL THEN
        RETURN;
    END IF;

    IF (
        SELECT count(*)
          FROM public.password_reset_tokens AS t
         WHERE t.user_id = account_id
           AND t.created_at > to_char(
               clock_timestamp() AT TIME ZONE 'UTC' - interval '1 hour',
               'YYYY-MM-DD"T"HH24:MI:SS'
           )
    ) >= 3 THEN
        RETURN;
    END IF;

    INSERT INTO public.password_reset_tokens(
        user_id, token_hash, expires_at, used_at, created_at
    ) VALUES (
        account_id, target_token_hash, target_expires_at, NULL, target_created_at
    )
    RETURNING id INTO issued_token_id;

    recipient_email := account_email;
    RETURN NEXT;
END
$function$;

CREATE OR REPLACE FUNCTION rescueiq_private.consume_password_reset_token(
    target_token_hash TEXT,
    target_password_hash TEXT,
    target_now TEXT
)
RETURNS BIGINT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    target_user_id BIGINT;
BEGIN
    UPDATE public.password_reset_tokens
       SET used_at = target_now
     WHERE token_hash = target_token_hash
       AND used_at IS NULL
       AND expires_at > target_now
    RETURNING user_id INTO target_user_id;

    IF target_user_id IS NULL THEN
        RETURN NULL;
    END IF;

    UPDATE public.users
       SET password = target_password_hash,
           session_version = session_version + 1
     WHERE id = target_user_id;

    UPDATE public.password_reset_tokens
       SET used_at = target_now
     WHERE user_id = target_user_id AND used_at IS NULL;

    INSERT INTO public.audit_events(
        actor_user_id, action, entity_type, entity_id, details_json, created_at
    ) VALUES (
        NULL, 'security.password_reset', 'user', target_user_id,
        '{"method":"email_token"}', target_now
    );

    RETURN target_user_id;
END
$function$;

CREATE OR REPLACE FUNCTION rescueiq_private.password_reset_token_is_valid(target_token_hash TEXT, target_now TEXT)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
    SELECT EXISTS (
        SELECT 1 FROM public.password_reset_tokens
         WHERE token_hash = target_token_hash
           AND used_at IS NULL
           AND expires_at > target_now
    )
$function$;

CREATE OR REPLACE FUNCTION rescueiq_private.invalidate_password_reset_token(target_token_hash TEXT, target_now TEXT)
RETURNS VOID
LANGUAGE sql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
    UPDATE public.password_reset_tokens
       SET used_at = target_now
     WHERE token_hash = target_token_hash AND used_at IS NULL
$function$;

REVOKE ALL ON FUNCTION rescueiq_private.password_reset_token_is_valid(TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION rescueiq_private.invalidate_password_reset_token(TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION rescueiq_private.password_reset_token_is_valid(TEXT, TEXT)
    TO rescueiq_app_runtime;
GRANT EXECUTE ON FUNCTION rescueiq_private.invalidate_password_reset_token(TEXT, TEXT)
    TO rescueiq_app_runtime;

REVOKE ALL ON FUNCTION rescueiq_private.issue_password_reset_token(TEXT, TEXT, TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION rescueiq_private.consume_password_reset_token(TEXT, TEXT, TEXT)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION rescueiq_private.issue_password_reset_token(TEXT, TEXT, TEXT, TEXT)
    TO rescueiq_app_runtime;
GRANT EXECUTE ON FUNCTION rescueiq_private.consume_password_reset_token(TEXT, TEXT, TEXT)
    TO rescueiq_app_runtime;

COMMIT;
