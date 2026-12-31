# Evidence scanning for Vercel + Supabase free tier

The primary no-purchase deployment does not run ClamAV inside Vercel. Vercel Functions are serverless and cannot reach a clamd daemon on the operator's laptop or a Docker-only network. The app supports a deferred local scanning workflow so unscanned files remain private and blocked.

## Vercel upload behavior

Set RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local in the Vercel environment.

- The Flask function validates file signature, structure, content type, size and SHA-256.
- Vercel uploads the file to the configured private Supabase Storage bucket under private/organization-evidence-pending/{organization_id}/.
- The evidence row is created with scan_status=UNKNOWN and scanned_at=NULL.
- The existing download endpoint rejects all evidence whose scan_status is not CLEAN.
- The admin review endpoint refuses APPROVE unless scan_status is CLEAN.
- The upload response explicitly says the document is waiting for the local scanner.

Vercel request bodies are limited to 4.5 MiB. The application caps evidence uploads at 3 MiB on Vercel to leave room for multipart overhead. Local/self-hosted execution retains the 10 MiB application limit. Do not increase the Vercel cap without implementing direct-to-Storage signed uploads.

## Local Windows scanner

Requirements:
- Docker Desktop / Docker CLI available on the operator's Windows PC.
- RescueIQ Python virtual environment with requirements-postgres.txt installed.
- Local .env containing the Supabase database connection and private Storage S3 credentials.
- Database schema already deployed for the current PR branch.
- Local scanner PC must be online while scans are processed.

Start the local ClamAV daemon:

    docker compose -f deploy/evidence-worker/docker-compose.vercel-local.yml up -d clamav

Then from the repository root, with the RescueIQ virtual environment active:

    .\scripts\run_local_evidence_scan.ps1

The PowerShell script:
1. Forces the scanner address to 127.0.0.1.
2. Starts the ClamAV/FreshClam container with a persistent signature volume.
3. Runs the existing bounded evidence rescan worker against Supabase.
4. Exits unsuccessfully if any records remain UNKNOWN or a scan/storage operation fails.

The scanner port is published only on 127.0.0.1:3310. Never change this to 0.0.0.0 or add a public firewall rule. FreshClam runs automatically and persists signatures in the Docker volume.

For the local worker .env, use RESCUEIQ_ENV=development, RESCUEIQ_DEMO_MODE=0, the Supabase Session Pooler URI (port 5432) or another supported persistent connection, the private Supabase S3 credentials, and no VERCEL=1 setting. Do not reuse the Vercel transaction-pooler connection string for pg_dump or assume a local worker should inherit Vercel environment variables. Keep .env outside Git.

## Quarantine-to-clean lifecycle

Pending objects stay in the private pending prefix while scan_status is UNKNOWN. The local worker retrieves the exact stored bytes, validates the stored content length, metadata SHA-256 and actual SHA-256, checks the ClamAV signature build date, and scans using clamd INSTREAM.

Only a CLEAN verdict triggers a copy to private/organization-evidence/{organization_id}/. The worker updates the database object key and scan status in one transaction; only after that transaction commits does it delete the pending object. If copying or database persistence fails, the evidence remains UNKNOWN and the new copy is cleaned up where possible. INFECTED and integrity-failed objects remain in the private pending prefix with QUARANTINED status.

The local worker is not an always-on service. If the PC is off, newly uploaded evidence remains blocked. This is the intended fail-closed behavior for the free-tier demo profile.

## Self-hosted alternative

deploy/evidence-worker/docker-compose.yml remains available for a separately provisioned private Linux host. It is not required for the Vercel + Supabase profile and must not be deployed unless an existing host/network is available without new spending. Do not expose ClamAV publicly.

## Operational acceptance

No ClamAV container has been started by this repository update. Before marking the local scanner operational, record the FreshClam signature date, clamd version, clean-file result, EICAR detection in a controlled staging-only exercise, malformed file rejection, scanner timeout behavior and recovery after a restart. Never use real emergency evidence for scanner acceptance.
