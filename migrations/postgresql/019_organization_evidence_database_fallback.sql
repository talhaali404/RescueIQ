-- RescueIQ National Emergency Network
-- Add bounded database-backed evidence storage for the no-cost university demo.
-- Applied to the existing RescueIQ Supabase project on 2027-01-02.
-- The live nullable BYTEA column was verified after application. Keep this
-- migration in source control so fresh and existing environments stay aligned.

ALTER TABLE public.organization_evidence
    ADD COLUMN IF NOT EXISTS content_bytes BYTEA;

COMMENT ON COLUMN public.organization_evidence.content_bytes IS
    'Optional bounded evidence bytes for the university-demo database storage fallback; NULL when stored in private Supabase Storage.';
