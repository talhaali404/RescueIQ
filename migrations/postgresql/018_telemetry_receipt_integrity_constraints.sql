-- RescueIQ device telemetry receipt integrity safeguards.
-- NOT VALID avoids an immediate scan of existing receipts while PostgreSQL
-- enforces the checks for every newly inserted or updated receipt.

BEGIN;

DO $telemetry_receipt_constraints$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.organization_device_telemetry_receipts'::regclass
          AND conname = 'organization_device_telemetry_receipts_sequence_positive'
    ) THEN
        ALTER TABLE public.organization_device_telemetry_receipts
            ADD CONSTRAINT organization_device_telemetry_receipts_sequence_positive
            CHECK (sequence > 0)
            NOT VALID;
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.organization_device_telemetry_receipts'::regclass
          AND conname = 'organization_device_telemetry_receipts_payload_hash_valid'
    ) THEN
        ALTER TABLE public.organization_device_telemetry_receipts
            ADD CONSTRAINT organization_device_telemetry_receipts_payload_hash_valid
            CHECK (payload_hash ~ '^[0-9a-f]{64}$')
            NOT VALID;
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'public.organization_device_telemetry_receipts'::regclass
          AND conname = 'organization_device_telemetry_receipts_current_location_flag_valid'
    ) THEN
        ALTER TABLE public.organization_device_telemetry_receipts
            ADD CONSTRAINT organization_device_telemetry_receipts_current_location_flag_valid
            CHECK (updated_current_location IN (0, 1))
            NOT VALID;
    END IF;
END
$telemetry_receipt_constraints$;

COMMIT;
