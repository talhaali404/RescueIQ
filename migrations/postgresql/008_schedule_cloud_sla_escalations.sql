-- Cloud-side Flask SLA and critical escalation scheduler.
-- Prerequisites (provision separately in Supabase Vault; never put values here):
--   rescueiq_escalation_cron_url    = exact HTTPS Vercel /api/cron/escalations URL
--   rescueiq_escalation_cron_secret = the high-entropy value configured as
--       RESCUEIQ_CRON_SECRET (preferred) or CRON_SECRET in Vercel.
-- The Flask endpoint runs the Python SLA/notification workflow and persists
-- the escalation heartbeat. This complements, rather than replaces, the
-- existing Supabase database escalation function schedule.
-- Apply only after the endpoint is deployed and its server-side secret matches
-- the Vault value. No secret is embedded in this migration or cron command.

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
     WHERE name = 'rescueiq_escalation_cron_url'
     ORDER BY created_at DESC
     LIMIT 1;

    SELECT decrypted_secret
      INTO endpoint_secret
      FROM vault.decrypted_secrets
     WHERE name = 'rescueiq_escalation_cron_secret'
     ORDER BY created_at DESC
     LIMIT 1;

    IF endpoint_url IS NULL OR endpoint_secret IS NULL THEN
        RAISE EXCEPTION
            'Escalation schedule requires endpoint URL and secret in Supabase Vault';
    END IF;

    IF endpoint_url !~ '^https://[A-Za-z0-9.-]+/api/cron/escalations$'
       OR length(endpoint_secret) < 32 THEN
        RAISE EXCEPTION 'Escalation cron Vault configuration is invalid';
    END IF;

    -- Remove every prior job with this name so a rerun cannot leave
    -- duplicate schedules behind if historical duplicates already exist.
    FOR existing_job_id IN
        SELECT jobid FROM cron.job WHERE jobname = 'rescueiq-flask-escalation-sla'
    LOOP
        PERFORM cron.unschedule(existing_job_id);
    END LOOP;

    PERFORM cron.schedule(
        'rescueiq-flask-escalation-sla',
        '* * * * *',
        $command$
            SELECT net.http_post(
                url := (
                    SELECT decrypted_secret
                      FROM vault.decrypted_secrets
                     WHERE name = 'rescueiq_escalation_cron_url'
                     ORDER BY created_at DESC
                     LIMIT 1
                ),
                headers := jsonb_build_object(
                    'Content-Type', 'application/json',
                    'X-RescueIQ-Cron-Secret', (
                        SELECT decrypted_secret
                          FROM vault.decrypted_secrets
                         WHERE name = 'rescueiq_escalation_cron_secret'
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
