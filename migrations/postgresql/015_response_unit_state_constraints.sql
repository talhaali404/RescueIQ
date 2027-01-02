-- RescueIQ response-unit state integrity.
-- Keep constraints NOT VALID for low-disruption rollout; PostgreSQL still
-- enforces them for all newly inserted or updated rows.

BEGIN;

DO $unit_state_constraints$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.organization_units'::regclass
          AND conname = 'organization_units_availability_valid'
    ) THEN
        ALTER TABLE public.organization_units
            ADD CONSTRAINT organization_units_availability_valid
            CHECK (availability IN ('AVAILABLE', 'BUSY', 'OFFLINE', 'MAINTENANCE'))
            NOT VALID;
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.organization_units'::regclass
          AND conname = 'organization_units_coordinates_valid'
    ) THEN
        ALTER TABLE public.organization_units
            ADD CONSTRAINT organization_units_coordinates_valid
            CHECK (
                (latitude IS NULL AND longitude IS NULL)
                OR (
                    latitude IS NOT NULL
                    AND longitude IS NOT NULL
                    AND latitude BETWEEN -90 AND 90
                    AND longitude BETWEEN -180 AND 180
                )
            )
            NOT VALID;
    END IF;
END
$unit_state_constraints$;

COMMIT;
