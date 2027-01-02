-- RescueIQ field-device lifecycle integrity safeguards.
-- NOT VALID avoids a blocking validation scan during rollout while PostgreSQL
-- enforces these checks for every newly inserted or updated device row.

BEGIN;

DO $device_constraints$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.organization_unit_devices'::regclass
          AND conname = 'organization_unit_devices_status_valid'
    ) THEN
        ALTER TABLE public.organization_unit_devices
            ADD CONSTRAINT organization_unit_devices_status_valid
            CHECK (status IN ('ACTIVE', 'REVOKED'))
            NOT VALID;
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.organization_unit_devices'::regclass
          AND conname = 'organization_unit_devices_sequence_nonnegative'
    ) THEN
        ALTER TABLE public.organization_unit_devices
            ADD CONSTRAINT organization_unit_devices_sequence_nonnegative
            CHECK (last_sequence >= 0)
            NOT VALID;
    END IF;
END
$device_constraints$;

COMMIT;
