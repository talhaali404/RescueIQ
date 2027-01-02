-- Support bounded per-unit location-history retention without scanning and
-- sorting every retained point for a unit on each telemetry batch.
CREATE INDEX IF NOT EXISTS idx_vehicle_location_unit_id_desc
    ON public.vehicle_location_history(unit_id, id DESC);
