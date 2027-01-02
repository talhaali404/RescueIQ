-- RescueIQ dispatch assignment ownership integrity.
-- A dispatch may only reference a response unit owned by the same organization.
-- NOT VALID preserves rollout compatibility with any pre-existing inconsistent rows
-- while PostgreSQL enforces the relationship for new and updated dispatch records.

BEGIN;

CREATE UNIQUE INDEX IF NOT EXISTS idx_org_units_id_organization
    ON public.organization_units(id, organization_id);

DO $dispatch_assignment_fk$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.dispatch_requests'::regclass
          AND conname = 'dispatch_requests_unit_organization_fk'
    ) THEN
        ALTER TABLE public.dispatch_requests
            ADD CONSTRAINT dispatch_requests_unit_organization_fk
            FOREIGN KEY (unit_id, organization_id)
            REFERENCES public.organization_units(id, organization_id)
            NOT VALID;
    END IF;
END
$dispatch_assignment_fk$;

COMMIT;
