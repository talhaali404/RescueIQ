-- RescueIQ dispatch query indexes.
-- Additive PostgreSQL migration; no existing rows are rewritten.
-- Supports organization inbox pagination across all statuses and incident-scoped
-- dispatch history/offer lookups. Existing status-filtered admin indexes remain.

BEGIN;

CREATE INDEX IF NOT EXISTS idx_dispatch_org_id_desc
    ON public.dispatch_requests(organization_id, id DESC);

CREATE INDEX IF NOT EXISTS idx_dispatch_incident_id_desc
    ON public.dispatch_requests(incident_id, id DESC);

COMMIT;
