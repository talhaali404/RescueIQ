-- RescueIQ National Emergency Network
-- Add bounded database-backed evidence storage for the no-cost university demo.
-- Apply through the approved Supabase migration workflow before deploying code
-- that reads/writes organization_evidence.content_bytes. This file is source-only;
-- it has not been executed against the live project.

ALTER TABLE public.organization_evidence
    ADD COLUMN IF NOT EXISTS content_bytes BYTEA;

COMMENT ON COLUMN public.organization_evidence.content_bytes IS
    'Optional bounded evidence bytes for the university-demo database storage fallback; NULL when stored in private Supabase Storage.';
