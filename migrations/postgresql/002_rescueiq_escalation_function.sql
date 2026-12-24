CREATE OR REPLACE FUNCTION public.rescueiq_process_escalations()
RETURNS void
LANGUAGE plpgsql
AS $$
DECLARE
    stamp TEXT := to_char(
        timezone('utc', clock_timestamp()),
        'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"'
    );
BEGIN
    WITH due AS (
        SELECT id
        FROM public.incidents
        WHERE severity = 'Critical'
          AND status = 'Pending'
          AND (assigned_to IS NULL OR btrim(assigned_to) = '')
          AND escalated_at IS NULL
          AND escalation_started_at IS NOT NULL
          AND btrim(escalation_started_at) <> ''
          AND escalation_started_at::timestamptz <= clock_timestamp() - interval '120 seconds'
        FOR UPDATE SKIP LOCKED
    ),
    updated AS (
        UPDATE public.incidents AS i
        SET escalated_at = stamp
        FROM due
        WHERE i.id = due.id
          AND i.escalated_at IS NULL
          AND i.status = 'Pending'
          AND (i.assigned_to IS NULL OR btrim(i.assigned_to) = '')
        RETURNING i.id
    )
    INSERT INTO public.escalation_history(incident_id, event_type, message, created_at)
    SELECT id, 'ESCALATED',
           'Critical incident #' || id::text || ' was unassigned for at least 2 minutes.',
           stamp
    FROM updated;

    INSERT INTO public.escalation_history(incident_id, event_type, message, created_at)
    SELECT i.id, 'CLEARED',
           'Escalation for incident #' || i.id::text || ' was cleared after assignment or status change.',
           stamp
    FROM public.incidents AS i
    WHERE i.escalated_at IS NOT NULL
      AND (
        (i.assigned_to IS NOT NULL AND btrim(i.assigned_to) <> '')
        OR i.status <> 'Pending'
      )
      AND NOT EXISTS (
        SELECT 1
        FROM public.escalation_history AS h
        WHERE h.incident_id = i.id
          AND h.event_type = 'CLEARED'
      );

    INSERT INTO public.worker_heartbeat(worker_name, last_seen_at)
    VALUES ('escalation', stamp)
    ON CONFLICT (worker_name) DO UPDATE
      SET last_seen_at = EXCLUDED.last_seen_at;
END;
$$;
