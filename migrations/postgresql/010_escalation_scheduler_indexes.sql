-- Supporting indexes for the cloud-triggered escalation and SLA workflow.
-- These indexes accelerate the due-critical scan and the per-incident event
-- existence checks used to keep escalation_history inserts idempotent.
-- Apply only in an approved migration window; this migration is source-only.

BEGIN;

CREATE INDEX IF NOT EXISTS idx_incidents_critical_escalation_due
    ON public.incidents (escalation_started_at, id)
    WHERE severity = 'Critical'
      AND status = 'Pending'
      AND escalated_at IS NULL
      AND (assigned_to IS NULL OR btrim(assigned_to) = '');

CREATE INDEX IF NOT EXISTS idx_escalation_history_incident_event
    ON public.escalation_history (incident_id, event_type);

COMMIT;
