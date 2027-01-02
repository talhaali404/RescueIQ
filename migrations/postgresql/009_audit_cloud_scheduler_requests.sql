-- Record pg_net enqueue acknowledgements for the two cloud scheduler jobs.
-- This records request IDs and enqueue time only; it does NOT assert that Vercel
-- accepted the request or that the workflow completed. Flask heartbeats remain
-- the authoritative completion signal.
--
-- Prerequisites: migrations 007 and 008 have been reviewed; Vault values are
-- configured; endpoint deployment is separately approved. Applying this
-- migration replaces the two named schedules with audited enqueue commands.

BEGIN;

CREATE TABLE IF NOT EXISTS public.cloud_scheduler_requests (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    scheduler_name TEXT NOT NULL
        CHECK (scheduler_name IN ('evidence_rescan', 'sla_escalation')),
    pg_net_request_id BIGINT NOT NULL,
    requested_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT cloud_scheduler_requests_request_unique
        UNIQUE (pg_net_request_id)
);

CREATE INDEX IF NOT EXISTS idx_cloud_scheduler_requests_recent
    ON public.cloud_scheduler_requests (scheduler_name, requested_at DESC);

ALTER TABLE public.cloud_scheduler_requests ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.cloud_scheduler_requests FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, DELETE ON TABLE public.cloud_scheduler_requests TO service_role;
DO $sequence_grant$
DECLARE
    identity_sequence TEXT;
BEGIN
    identity_sequence := pg_get_serial_sequence(
        'public.cloud_scheduler_requests',
        'id'
    );
    IF identity_sequence IS NULL THEN
        RAISE EXCEPTION 'Cloud scheduler request identity sequence is missing';
    END IF;
    EXECUTE format(
        'GRANT USAGE, SELECT ON SEQUENCE %s TO service_role',
        identity_sequence
    );
END
$sequence_grant$;

DO $schedule$
DECLARE
    endpoint_url TEXT;
    endpoint_secret TEXT;
    existing_job_id BIGINT;
BEGIN
    SELECT decrypted_secret INTO endpoint_url
      FROM vault.decrypted_secrets
     WHERE name = 'rescueiq_evidence_cron_url'
     ORDER BY created_at DESC LIMIT 1;
    SELECT decrypted_secret INTO endpoint_secret
      FROM vault.decrypted_secrets
     WHERE name = 'rescueiq_evidence_cron_secret'
     ORDER BY created_at DESC LIMIT 1;

    IF endpoint_url IS NULL OR endpoint_secret IS NULL
       OR endpoint_url !~ '^https://[A-Za-z0-9.-]+/api/cron/evidence-rescan$'
       OR length(endpoint_secret) < 32 THEN
        RAISE EXCEPTION 'Evidence scheduler Vault configuration is missing or invalid';
    END IF;

    FOR existing_job_id IN
        SELECT jobid FROM cron.job WHERE jobname = 'rescueiq-evidence-rescan'
    LOOP
        PERFORM cron.unschedule(existing_job_id);
    END LOOP;

    PERFORM cron.schedule(
        'rescueiq-evidence-rescan',
        '* * * * *',
        $command$
            WITH enqueued AS (
                SELECT net.http_post(
                    url := (
                        SELECT decrypted_secret FROM vault.decrypted_secrets
                         WHERE name = 'rescueiq_evidence_cron_url'
                         ORDER BY created_at DESC LIMIT 1
                    ),
                    headers := jsonb_build_object(
                        'Content-Type', 'application/json',
                        'X-RescueIQ-Evidence-Cron-Secret', (
                            SELECT decrypted_secret FROM vault.decrypted_secrets
                             WHERE name = 'rescueiq_evidence_cron_secret'
                             ORDER BY created_at DESC LIMIT 1
                        )
                    ),
                    body := '{}'::jsonb,
                    timeout_milliseconds := 55000
                ) AS request_id
            )
            INSERT INTO public.cloud_scheduler_requests
                (scheduler_name, pg_net_request_id)
            SELECT 'evidence_rescan', request_id FROM enqueued
            WHERE request_id IS NOT NULL;

            DELETE FROM public.cloud_scheduler_requests
             WHERE requested_at < clock_timestamp() - interval '7 days';
        $command$
    );

    SELECT decrypted_secret INTO endpoint_url
      FROM vault.decrypted_secrets
     WHERE name = 'rescueiq_escalation_cron_url'
     ORDER BY created_at DESC LIMIT 1;
    SELECT decrypted_secret INTO endpoint_secret
      FROM vault.decrypted_secrets
     WHERE name = 'rescueiq_escalation_cron_secret'
     ORDER BY created_at DESC LIMIT 1;

    IF endpoint_url IS NULL OR endpoint_secret IS NULL
       OR endpoint_url !~ '^https://[A-Za-z0-9.-]+/api/cron/escalations$'
       OR length(endpoint_secret) < 32 THEN
        RAISE EXCEPTION 'Escalation scheduler Vault configuration is missing or invalid';
    END IF;

    FOR existing_job_id IN
        SELECT jobid FROM cron.job WHERE jobname = 'rescueiq-flask-escalation-sla'
    LOOP
        PERFORM cron.unschedule(existing_job_id);
    END LOOP;

    PERFORM cron.schedule(
        'rescueiq-flask-escalation-sla',
        '* * * * *',
        $command$
            WITH enqueued AS (
                SELECT net.http_post(
                    url := (
                        SELECT decrypted_secret FROM vault.decrypted_secrets
                         WHERE name = 'rescueiq_escalation_cron_url'
                         ORDER BY created_at DESC LIMIT 1
                    ),
                    headers := jsonb_build_object(
                        'Content-Type', 'application/json',
                        'X-RescueIQ-Cron-Secret', (
                            SELECT decrypted_secret FROM vault.decrypted_secrets
                             WHERE name = 'rescueiq_escalation_cron_secret'
                             ORDER BY created_at DESC LIMIT 1
                        )
                    ),
                    body := '{}'::jsonb,
                    timeout_milliseconds := 55000
                ) AS request_id
            )
            INSERT INTO public.cloud_scheduler_requests
                (scheduler_name, pg_net_request_id)
            SELECT 'sla_escalation', request_id FROM enqueued
            WHERE request_id IS NOT NULL;

            DELETE FROM public.cloud_scheduler_requests
             WHERE requested_at < clock_timestamp() - interval '7 days';
        $command$
    );
END
$schedule$;

COMMIT;
