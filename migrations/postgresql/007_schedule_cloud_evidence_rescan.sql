-- Cloud-side evidence rescan schedule for the existing Supabase project.
-- Prerequisites (provision separately in Supabase Vault; never place values here):
--   rescueiq_evidence_cron_url    = exact HTTPS Vercel /api/cron/evidence-rescan URL
--   rescueiq_evidence_cron_secret = high-entropy random secret (32+ characters)
-- This migration schedules one bounded Vercel invocation per minute. Each
-- invocation processes at most one due object and fails closed on scanner errors.
-- Apply only in an approved migration window after the Vercel endpoint is
-- deployed and its server-side RESCUEIQ_EVIDENCE_CRON_SECRET matches the Vault
-- secret. This file does not create secrets or deploy the endpoint.

BEGIN;

DO $schedule$
DECLARE
    endpoint_url TEXT;
    endpoint_secret TEXT;
    existing_job_id BIGINT;
BEGIN
    SELECT decrypted_secret
      INTO endpoint_url
      FROM vault.decrypted_secrets
     WHERE name = 'rescueiq_evidence_cron_url'
     ORDER BY created_at DESC
     LIMIT 1;

    SELECT decrypted_secret
      INTO endpoint_secret
      FROM vault.decrypted_secrets
     WHERE name = 'rescueiq_evidence_cron_secret'
     ORDER BY created_at DESC
     LIMIT 1;

    IF endpoint_url IS NULL OR endpoint_secret IS NULL THEN
        RAISE EXCEPTION
            'Evidence rescan schedule requires both endpoint URL and secret in Supabase Vault';
    END IF;

    IF endpoint_url !~ '^https://[A-Za-z0-9.-]+/api/cron/evidence-rescan$'
       OR length(endpoint_secret) < 32 THEN
        RAISE EXCEPTION
            'Evidence rescan Vault configuration is invalid';
    END IF;

    -- Remove every prior job with this name so a rerun cannot leave
    -- duplicate schedules behind if historical duplicates already exist.
    FOR existing_job_id IN
        SELECT jobid FROM cron.job WHERE jobname = 'rescueiq-evidence-rescan'
    LOOP
        PERFORM cron.unschedule(existing_job_id);
    END LOOP;

    PERFORM cron.schedule(
        'rescueiq-evidence-rescan',
        '* * * * *',
        $command$
            SELECT net.http_post(
                url := (
                    SELECT decrypted_secret
                      FROM vault.decrypted_secrets
                     WHERE name = 'rescueiq_evidence_cron_url'
                     ORDER BY created_at DESC
                     LIMIT 1
                ),
                headers := jsonb_build_object(
                    'Content-Type', 'application/json',
                    'X-RescueIQ-Evidence-Cron-Secret', (
                        SELECT decrypted_secret
                          FROM vault.decrypted_secrets
                         WHERE name = 'rescueiq_evidence_cron_secret'
                         ORDER BY created_at DESC
                         LIMIT 1
                    )
                ),
                body := '{}'::jsonb,
                timeout_milliseconds := 55000
            );
        $command$
    );
END
$schedule$;

COMMIT;
