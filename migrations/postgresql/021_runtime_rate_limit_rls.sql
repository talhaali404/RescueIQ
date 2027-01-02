BEGIN;

-- The PostgreSQL-backed Flask-Limiter uses a shared, hashed-key counter table
-- from every authenticated request. Keep it available to the runtime role while
-- leaving the table inaccessible to anon/authenticated browser roles.
GRANT SELECT, INSERT, UPDATE, DELETE
ON TABLE public.rate_limit_counters TO rescueiq_app_runtime;

ALTER TABLE public.rate_limit_counters ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.rate_limit_counters FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS rescueiq_runtime_rate_limit_access
ON public.rate_limit_counters;
CREATE POLICY rescueiq_runtime_rate_limit_access
ON public.rate_limit_counters
FOR ALL TO rescueiq_app_runtime
USING (true)
WITH CHECK (true);

COMMIT;
