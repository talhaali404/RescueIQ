-- RescueIQ dispatch lifecycle integrity safeguards.
-- NOT VALID avoids a blocking table scan during rollout while PostgreSQL
-- enforces these checks for every newly inserted or updated row.

BEGIN;

DO $dispatch_constraints$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.dispatch_requests'::regclass
          AND conname = 'dispatch_requests_status_valid'
    ) THEN
        ALTER TABLE public.dispatch_requests
            ADD CONSTRAINT dispatch_requests_status_valid
            CHECK (status IN (
                'PENDING', 'ACCEPTED', 'REJECTED', 'CONFIRMED', 'CANCELLED'
            )) NOT VALID;
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.dispatch_requests'::regclass
          AND conname = 'dispatch_requests_confirmed_assignment_complete'
    ) THEN
        ALTER TABLE public.dispatch_requests
            ADD CONSTRAINT dispatch_requests_confirmed_assignment_complete
            CHECK (
                status <> 'CONFIRMED'
                OR (
                    unit_id IS NOT NULL
                    AND confirmed_by IS NOT NULL
                    AND confirmed_at IS NOT NULL
                )
            ) NOT VALID;
    END IF;
END
$dispatch_constraints$;

COMMIT;
