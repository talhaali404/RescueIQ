BEGIN;

-- Health endpoints only need read access to the two scheduler/worker heartbeat
-- rows. Keep writes owned by the trusted service_role worker and do not expose
-- unrelated heartbeat names to the application runtime role.
GRANT SELECT ON TABLE public.worker_heartbeat TO rescueiq_app_runtime;

DROP POLICY IF EXISTS rescueiq_runtime_worker_health_read
ON public.worker_heartbeat;

CREATE POLICY rescueiq_runtime_worker_health_read
ON public.worker_heartbeat
FOR SELECT
TO rescueiq_app_runtime
USING (worker_name IN ('escalation', 'evidence_rescan'));

COMMIT;
