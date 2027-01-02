-- Shared fixed-window rate-limit counters for Vercel serverless instances.
-- Keys are SHA-256 hashes; raw IP addresses and user identifiers are not stored.

BEGIN;

CREATE TABLE IF NOT EXISTS public.rate_limit_counters (
    key_hash TEXT PRIMARY KEY CHECK (length(key_hash) = 64),
    counter BIGINT NOT NULL CHECK (counter >= 0),
    expires_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_rate_limit_counters_expiry
    ON public.rate_limit_counters(expires_at);

ALTER TABLE public.rate_limit_counters ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.rate_limit_counters FROM anon, authenticated;
GRANT ALL ON TABLE public.rate_limit_counters TO service_role;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'rate_limit_counters'
          AND policyname = 'rescueiq_service_role_access'
    ) THEN
        CREATE POLICY rescueiq_service_role_access
            ON public.rate_limit_counters
            FOR ALL TO service_role
            USING (true)
            WITH CHECK (true);
    END IF;

    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_cron')
       AND NOT EXISTS (
           SELECT 1 FROM cron.job WHERE jobname = 'rescueiq-rate-limit-cleanup'
       ) THEN
        PERFORM cron.schedule(
            'rescueiq-rate-limit-cleanup',
            '*/10 * * * *',
            'DELETE FROM public.rate_limit_counters WHERE expires_at < NOW() - INTERVAL ''1 day'''
        );
    END IF;
END
$$;

COMMIT;
