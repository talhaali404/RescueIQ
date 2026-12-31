# RescueIQ Vercel + Supabase free-tier staging runbook

This is the primary no-purchase deployment profile. It uses the existing Vercel Hobby team and existing Supabase RescueIQ project. It does not create paid infrastructure, a VPS, Redis, a WebSocket host or a paid backup destination.

**Not for real emergency operations:** free-tier quotas, local-only malware scanning, ephemeral rate limits, polling-based realtime and manual backups do not provide an emergency-services availability/security SLA.

## 0. Existing project safety

- Existing Supabase project RescueIQ is active in Mumbai (ap-south-1).
- The project contains existing application data. Do not reset, recreate, seed over, or run destructive SQL against it.
- The connected Vercel team is Hobby. No new Vercel project or deployment was created here.
- The connected Supabase project listing did not expose its subscription tier. Configure against Free quotas and confirm the dashboard before use.
- The current table inventory did not show the PR #53 National Emergency Network tables. Review/apply schema separately after a verified backup; this runbook does not apply migrations.

## 1. Vercel + Supabase database

1. Use the existing Vercel Hobby team and existing Supabase RescueIQ project.
2. Keep Vercel Functions in Mumbai/bom1 as declared in vercel.json.
3. In Supabase Connect, copy the shared Transaction Pooler connection URI (port 6543) for the Vercel runtime. Use the exact host and project-scoped username shown by Supabase.
4. Configure RESCUEIQ_DATABASE_URL and the one-connection pool settings from docs/VERCEL_SUPABASE_FREE_TIER_ARCHITECTURE.md.
5. Psycopg uses TLS and disables prepared statements in the Vercel runtime.
6. Use the existing Supabase database only; do not create another project or alter live rows.

## 2. Private Supabase Storage

1. In the existing Supabase project, create a private evidence bucket. Keep public access disabled.
2. Enable the S3 protocol in Storage settings and generate the S3 access key pair.
3. Copy the exact S3 endpoint and region from the dashboard.
4. Set the RESCUEIQ_EVIDENCE_STORAGE_* variables in Vercel and the operator's local .env.
5. S3 access keys bypass Storage RLS and have broad project Storage access. Keep them server-only. Do not put them in frontend variables or Git.
6. The Vercel application upload limit is 3 MiB to remain below the 4.5 MiB function body limit.

## 3. Deferred ClamAV on the operator PC

1. Set RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local in Vercel.
2. Leave RESCUEIQ_CLAMAV_HOST unset in Vercel. Do not expose clamd to the internet.
3. Configure a separate local .env on the Windows scanning PC with RESCUEIQ_ENV=development, RESCUEIQ_DEMO_MODE=0, Supabase database and private Storage credentials, and no VERCEL=1.
4. Activate the existing RescueIQ Python virtual environment.
5. Start the local scanner:
   
   docker compose -f deploy/evidence-worker/docker-compose.vercel-local.yml up -d clamav

6. Run the bounded scan worker:
   
   .\scripts\run_local_evidence_scan.ps1

7. The worker verifies object size and SHA-256, checks signature freshness, scans bytes and promotes only CLEAN files out of the private pending prefix.
8. If the PC is offline or ClamAV is unavailable, evidence remains UNKNOWN and cannot be downloaded or approved.

This is manual/local scanning, not an always-on malware service. The separate full-host Docker stack remains an optional self-hosted alternative and is not needed for Vercel.

## 4. Redis, WebSocket and realtime

- Do not deploy the Redis Compose service or separate realtime gateway for this free-tier profile.
- Leave RESCUEIQ_REALTIME_REDIS_URL and RESCUEIQ_REALTIME_WS_URL unset.
- Existing REST polling remains authoritative. Redis Pub/Sub and the optional WebSocket gateway are not used.
- Supabase Realtime Broadcast can be considered later, but private channels require a secure JWT bridge from Flask's custom session auth and RLS policies. No public channel or service-role browser key is permitted.

## 5. Rate limiting

Set RESCUEIQ_RATE_LIMIT_STORAGE_URI=memory:// and RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT=1 only for a limited Vercel exhibition deployment. This allows the existing explicit Vercel exception. It is per warm function instance and resets on cold starts/scale-out; it is not global protection. Do not claim production abuse resistance.

## 6. Free-tier backup process

Supabase Free has no automatic daily database backup. Use the existing local backup scripts from a Windows PC:

1. Install pg_dump and pg_restore.
2. Use the Supabase direct connection or shared Session Pooler (port 5432) for pg_dump; do not use the Transaction Pooler for backup/restore.
3. Run python scripts/backup_databases.py --output-dir "$HOME/RescueIQBackups".
4. Run python scripts/verify_backups.py against the timestamped folder.
5. Encrypt the backup before copying it off-device. The current backup script checksums but does not encrypt.
6. Store the encrypted copy on a separate drive and, if already available, an existing personal cloud drive. Do not buy a destination for this profile.
7. Retain the decryption secret separately and periodically verify an isolated restore.

The Restic off-site workflow remains optional only when the operator already has an approved remote repository and Restic installed. It is not required by the free-tier profile and must not trigger paid provisioning.

## 7. Monitoring and limits

- Use Vercel deployment/runtime dashboards and Supabase project dashboard for basic visibility.
- No independent 24/7 monitor or external alert service is provisioned.
- Supabase Free published quotas include 500 MB database, 1 GB file storage, 5 GB egress and 5 GB cached egress; Free projects may pause after one week of inactivity and do not include automatic backups.
- Vercel Hobby includes a function invocation allowance and 300-second maximum function duration. The current app function remains configured for 60 seconds.
- Vercel Hobby is for personal/non-commercial use. Confirm the plan terms before any commercial or agency use.

## 8. Acceptance gates

Do not mark infrastructure operational until actual staging evidence exists:

- Vercel preview responds and connects to Supabase through the Transaction Pooler.
- Supabase private bucket denies unauthenticated/public reads.
- Uploads land in pending prefix with UNKNOWN state.
- Local ClamAV clean sample is promoted only after scan; EICAR sample is quarantined in a controlled test.
- Integrity mismatch and scanner outage never result in CLEAN.
- Cross-organization download is denied.
- Polling recovers dispatch/conversation updates without Redis.
- Manual database backup manifest verifies and isolated restore succeeds.
- Storage/database quotas and project pause status are monitored.

No tests, builds, deployment, database migration or staging acceptance was performed as part of preparing this runbook. PR #53 remains open and draft.
