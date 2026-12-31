> **CURRENT PRODUCTION RULE:** All production operations must be cloud-native. Historical Windows Task Scheduler, systemd, local ClamAV, local backup, and local restore instructions later in this file are superseded and must not be used for production. See [docs/CLOUD_NATIVE_PRODUCTION_ARCHITECTURE.md](docs/CLOUD_NATIVE_PRODUCTION_ARCHITECTURE.md).

> **LATEST STATUS (2026-12-31):** This cloud-native readiness tracker supersedes historical PC-hosted instructions below. See the current provider audit appended at the end. Production must not depend on the developer PC.\n\n# RescueIQ Infrastructure Readiness — Vercel + Supabase Free Tier

Repository: talhaali404/RescueIQ  
PR: #53 — feature/national-emergency-network (keep open/draft; no merge/deploy)

**Deployment constraint:** no paid hosting, subscriptions, Redis, VPS, dedicated gateway or paid storage/backup destination. This tracker supersedes the earlier generic self-hosted staging plan and targets the existing Vercel Hobby team and existing Supabase RescueIQ project.

## Status definitions

- **NOT STARTED** — no meaningful preparation exists.
- **CONFIGURATION PREPARED** — repository-side configuration exists; provider settings/operator action remain.
- **READY FOR PROVISIONING** — exact free-tier setup inputs and steps are documented.
- **PROVISIONED** — external service exists and is configured, but acceptance evidence is incomplete.
- **OPERATIONALLY VERIFIED** — staging acceptance evidence is recorded.
- **BLOCKED** — cannot proceed without a named dependency, credential, approval or environment.

## Observed account/project context

| Item | Observed state |
|---|---|
| Vercel team | Hobby plan |
| Vercel Git project | No linked project for this repository appeared in the connected team lookup |
| Supabase project | Existing RescueIQ project, ACTIVE_HEALTHY |
| Supabase region | ap-south-1 (Mumbai) |
| Supabase subscription tier | Not exposed by project listing; plan against Free quotas until dashboard confirms |
| Supabase Edge Functions | No Edge Functions listed in the existing project |
| Existing database | Populated application tables/data are present; no data was changed |
| National Emergency Network schema | Not present in the public table inventory at inspection time; no migration applied |

No Vercel project, Supabase project, bucket, credential, DNS record or paid resource was created.

## Readiness matrix

| Component | State | Current preparation/evidence | Outstanding action |
|---|---|---|---|
| Vercel Hobby Flask runtime | CONFIGURATION PREPARED | Existing vercel.json, Mumbai bom1, serverless pool defaults | Link/confirm existing Git project and set Vercel environment variables |
| Supabase PostgreSQL | PROVISIONED | Existing RescueIQ project active in Mumbai; app tables/data exist | Confirm Free plan/quotas; configure Transaction Pooler URI in Vercel; separately apply reviewed Network schema |
| Supabase private evidence Storage | READY FOR PROVISIONING | Existing S3-compatible storage integration; private-only application access; deferred pending prefix; integrity checks; setup guide | Create private bucket in existing project, enable S3 protocol, set server-only credentials and verify |
| Malware scanning | BLOCKED / NOT APPROVED | Existing local and external-cloud scanner assets are non-target development/historical artifacts; Vercel + Supabase-only managed scanning is not provisioned | Keep evidence UNKNOWN and fail-closed; do not require a PC worker or provision another cloud provider |
| Redis | NOT REQUIRED for free profile | REST polling remains authoritative; Redis integration remains optional | Do not provision. Consider only if a free managed endpoint already exists and is approved |
| Separate WebSocket gateway | NOT REQUIRED for free profile | WebSocket URL remains unset; REST polling fallback retained | Do not provision. Future Supabase Realtime requires secure auth/JWT/RLS integration |
| Rate limiting | CONFIGURATION PREPARED with limitation | Existing explicit Vercel memory:// exception | Set RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT=1 for exhibition only; per-instance counters are not global |
| Database backup and AES-256-GCM encryption | OPTIONAL / OUTSIDE PHASE 1 | Existing repository-side backup and encryption utilities remain available as operator tooling | No Phase 1 action; independent automated cloud backup/DR deferred to a separately approved future phase |
| Off-site Restic replication | BLOCKED / OPTIONAL | Existing Restic replication and repository check scripts remain | Requires an already-owned remote repository and Restic; no paid destination will be created |
| Monitoring | CONFIGURATION PREPARED / LIMITED | Vercel and Supabase dashboards; application health endpoints | No independent 24/7 monitor/alert service in the no-purchase profile |
| Operational verification | BLOCKED | Acceptance checklist documented | Staging environment configuration and safe synthetic evidence required |
| Final production acceptance | NOT STARTED | Scope documented | Full acceptance, security/reliability testing, Android device acceptance, agency/legal sign-off and separate release approval |

## 1. Vercel Hobby runtime

### Files
- vercel.json — existing Flask Python Function, Mumbai region (bom1), 60-second configured duration.
- app.py — Vercel database pool defaults to one connection, TLS required, prepared statements disabled.
- organization_network.py — Vercel evidence request size capped at 3 MiB.

### Environment variables
- RESCUEIQ_ENV=production
- RESCUEIQ_DEMO_MODE=0
- SECRET_KEY — server-side secret
- RESCUEIQ_DATABASE_URL — Supabase shared Transaction Pooler URI (port 6543), exact URI from Supabase Connect panel
- RESCUEIQ_DB_POOL_MIN_SIZE=1
- RESCUEIQ_DB_POOL_MAX_SIZE=1
- RESCUEIQ_DB_POOL_TIMEOUT_SECONDS=5
- RESCUEIQ_RATE_LIMIT_STORAGE_URI=memory://
- RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT=1 (exhibition-only; not globally shared)
- RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local
- Supabase Storage variables listed below

Vercel Hobby is intended for personal/non-commercial use. Quotas and function limits apply. Do not claim emergency-services SLA or production readiness.

## 2. Supabase PostgreSQL

Existing project is active in Mumbai. Vercel must use Supabase shared Transaction Pooler, not a direct connection. Transaction pooler does not support prepared statements; the Vercel Psycopg configuration disables them. Use TLS and a single connection per warm function instance.

Local backup commands should use direct PostgreSQL connection or the shared Session Pooler (port 5432), not the Transaction Pooler.

The inspected public table inventory did not show National Emergency Network tables. No migration was applied because the project already contains application data. Review the schema and take a verified backup before any separate migration. Never reset or recreate this project.

## 3. Private Supabase evidence Storage

### Required environment variables
- RESCUEIQ_EVIDENCE_STORAGE_PROVIDER=supabase
- RESCUEIQ_EVIDENCE_S3_BUCKET
- RESCUEIQ_EVIDENCE_S3_REGION
- RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL
- RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID
- RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY

Create a private bucket in the existing project; no new project is required. Keep all objects private and use only server-side credentials. Supabase S3 access keys bypass Storage RLS and grant broad project Storage access; they are not bucket-scoped. Never expose them in browser/mobile code or public build variables.

Vercel request bodies are limited to 4.5 MiB; the app caps uploads at 3 MiB in Vercel mode. Larger uploads require a future direct-to-Storage signed-upload design.

## 4. ClamAV local deferred scanning

### Files
- deploy/evidence-worker/docker-compose.vercel-local.yml
- deploy/evidence-worker/README.md
- scripts/run_local_evidence_scan.ps1
- scripts/rescan_organization_evidence.py
- organization_network.py

### Vercel mode
- RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local
- RESCUEIQ_CLAMAV_HOST unset in Vercel.
- Upload objects are written to the private pending prefix and database scan_status remains UNKNOWN.
- Download and approval endpoints reject UNKNOWN.
- Local worker checks actual bytes and SHA-256, verifies ClamAV signature freshness and scans using clamd.
- Only CLEAN results are promoted into the normal private evidence prefix and switched to CLEAN in the database.
- Infected, corrupt, malformed, stale-signature or unavailable-scanner cases remain blocked/quarantined.

### Local scanner environment
- Docker Desktop/Docker CLI on the Windows operator PC.
- Local .env with RESCUEIQ_ENV=development, RESCUEIQ_DEMO_MODE=0, Supabase DB and Storage settings.
- RESCUEIQ_CLAMAV_HOST=127.0.0.1
- RESCUEIQ_CLAMAV_PORT=3310
- RESCUEIQ_CLAMAV_TIMEOUT=30
- RESCUEIQ_CLAMAV_MAX_SIGNATURE_AGE_SECONDS=604800

Start with docker compose -f deploy/evidence-worker/docker-compose.vercel-local.yml up -d clamav and run scripts/run_local_evidence_scan.ps1. The scanner binds to loopback only. If the PC is off, evidence stays UNKNOWN and unavailable. This is not always-on malware protection and is not suitable for real emergency evidence.

The original full private-host Docker stack remains an optional self-hosted alternative, not part of the no-purchase deployment.

## 5. Realtime without Redis/gateway

- Keep RESCUEIQ_REALTIME_REDIS_URL unset.
- Keep RESCUEIQ_REALTIME_WS_URL unset.
- Do not provision Redis or the separate WebSocket gateway.
- Existing REST polling is the authoritative recovery path.
- Supabase Realtime Broadcast may be integrated later, but the current Flask app uses custom cookie sessions rather than Supabase Auth. Private Realtime channels require a reviewed JWT bridge and RLS policies that map app users and organization memberships. Do not use public emergency channels or browser service-role keys.

## 6. Backups without paid storage

Supabase Free does not include automatic database backups or PITR. RescueIQ now has repository-side version-2 backup coverage metadata, SHA-256 verification and an AES-256-GCM authenticated encryption envelope. Encryption and recovery remain unverified until an operator runs the documented workflow.

No-purchase manual process:
1. Install pg_dump and pg_restore on Windows.
2. Use direct DB or Supabase Session Pooler URI for pg_dump.
3. Run scripts/backup_databases.py to an external local folder.
4. Run scripts/verify_backups.py.
5. Encrypt the output using an encrypted drive or independently verified encrypted archive.
6. Keep a copy on a separate drive and, if already available, an existing personal cloud drive. Do not upload plaintext DB dumps.
7. Periodically verify recovery in a new isolated database/directory.

Restic replication remains optional only if the user already has an approved remote repository and Restic. No new paid repository will be provisioned.

## 7. Free-tier constraints

Plan against the published Supabase Free limits until the dashboard confirms the current subscription:
- 500 MB Postgres database
- 1 GB file storage
- 5 GB egress and 5 GB cached egress
- Free projects may pause after one week of inactivity
- No automatic daily database backups or PITR

Vercel Hobby includes 300-second maximum Function duration; the app currently sets 60 seconds. The function body limit is 4.5 MiB. Hobby usage is quota-limited and subject to personal/non-commercial plan terms.

The no-purchase profile has known risks: manual malware worker downtime, per-instance rate limits, polling latency, manual backups, no independent 24/7 monitor and no uptime SLA.

## 8. Operational verification plan (not executed)

1. Vercel: preview deployment, environment variables, serverless function and pooler connectivity.
2. Supabase: private bucket policy, credentials, object upload/download through server, quotas and project status.
3. Evidence: pending UNKNOWN upload, local CLEAN promotion, EICAR quarantine, integrity mismatch, stale signatures and scanner outage fail-closed behavior.
4. Authorization: cross-organization evidence access denied; approval/download remain blocked before CLEAN.
5. Realtime: polling recovers message/dispatch changes without Redis.
6. Backup: pg_dump archive integrity, manifest checksums and isolated restore.
7. Record timestamps, redacted output, software versions and operator identity.

No acceptance tests were run. Do not mark OPERATIONALLY VERIFIED without evidence.

## 9. Final production acceptance

NOT STARTED. Requires a funded/approved always-on malware scanning design, global rate limiting, secure private realtime, automated off-site backups, independent monitoring, full tests/security/performance work, Android physical-device acceptance, agency identity/legal approvals and a separate production release decision.

## Current execution boundary

This is repository-side preparation for the existing Vercel/Supabase stack. No new project, bucket, secret, deployment, migration, backup, DNS or paid resource was created. No tests/builds/lint/QA/runtime checks were run. PR #53 remains open and draft, unmerged and undeployed.

## 10. Backup encryption and disaster recovery implementation — repository state

### Database coverage
- `scripts/backup_databases.py` now distinguishes the actual runtime topology.
- PostgreSQL mode: `RESCUEIQ_DATABASE_URL` selects the one shared PostgreSQL database used by the core app, Butterfly and Drone modules through `rescueiq_db.connect_database`. A single custom-format `pg_dump` captures schema and data in one PostgreSQL transaction snapshot. The manifest identifies the shared database and its three application scopes.
- SQLite mode: three independently configured files are required: core (`RESCUEIQ_DB_PATH`, default `rescueiq.db`), Butterfly (`RESCUEIQ_BUTTERFLY_DB_PATH`, default `butterfly_effect.db`) and Drone (`RESCUEIQ_DRONE_DB_PATH`, default `drone_rescue.db`). A missing configured file fails the backup; it is not silently skipped. Each uses SQLite's online backup API and integrity check.
- SQLite databases are snapshotted independently; there is no cross-database atomic snapshot. The manifest records start/completion timestamps per database. PostgreSQL uses one shared database snapshot.
- Manifest format v2 records backend, database identity, schema/data coverage, snapshot timestamps, file size and SHA-256. `scripts/verify_backups.py` retains v1 compatibility and enforces the complete v2 database set.

### Authenticated encryption format
- Implementation: `scripts/backup_crypto.py`, using the maintained `cryptography` package already in `requirements.txt`.
- Format identifier: `RIBK`, version 1. Layout: 8-byte magic, 4-byte big-endian JSON header length, canonical JSON header, AES-GCM ciphertext, 16-byte authentication tag.
- Cipher: AES-256-GCM, 32-byte key, fresh 12-byte CSPRNG nonce per encryption, header bytes supplied as GCM additional authenticated data.
- Header carries format/version, algorithm, key ID (first 16 hex characters of SHA-256(key)), creation time, TAR archive type, plaintext size, plaintext SHA-256 and Base64 nonce. Header tampering, ciphertext corruption, wrong key and tag tampering fail authentication or metadata checks.
- The backup directory is verified before packaging. Decryption authenticates the complete ciphertext before extracting anything, validates the decrypted archive paths/entry types, then re-runs the backup manifest and database-file verifier. Output paths are never overwritten.
- Temporary plaintext TAR data is deleted in normal completion/failure handling. A power loss or forced termination can leave a hidden temporary file; administrators must inspect and remove stale `.rescueiq-plain-*`, `.rescueiq-authenticated-*` and `.partial` files on the protected backup volume before reusing it. Do not treat a partial encrypted file as a completed backup.

### Key management
- Generate a new 256-bit key without overwriting an existing file:
  `python scripts/backup_crypto.py generate-key --output "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key"`
- The generated key is Base64-encoded, created exclusively (existing file causes failure), and restricted to the current Windows account using `icacls`; POSIX key files are mode 0600 and the reader rejects broader POSIX permissions.
- Supply the key using `--key-file` or `RESCUEIQ_BACKUP_ENCRYPTION_KEY` (Base64 of exactly 32 bytes). Never put the key in the repository, backup folder, encrypted archive, command-line literal, logs, screenshots or chat.
- Keep an offline recovery copy in a separate physically protected location, independent of the backup media. Do not keep the only key copy beside the encrypted backup.
- Rotation: generate a new, separately named key file; encrypt future backups with it; retain old keys until every backup encrypted with each key has passed retention expiry and recovery requirements. Never overwrite/reuse a key file. Key ID identifies the required key version; it does not reveal the key.
- Losing a key makes backups encrypted with it unrecoverable. There is no escrow or key recovery backdoor.

### Windows operator workflow
From the repository root in PowerShell:

`python scripts/backup_crypto.py generate-key --output "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key"`

`.scriptsackup_and_encrypt.ps1 -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key"`

To remove the plaintext backup directory only after encryption and authenticated-decryption verification:

`.scriptsackup_and_encrypt.ps1 -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key" -RemovePlaintextAfterEncryption`

The removal switch deletes the ordinary plaintext directory after verification; it is not guaranteed secure erasure on SSDs, snapshots, journals or synchronized folders. Store encrypted output on a separate already-owned drive. Do not upload plaintext DB dumps.

### Decryption and database recovery
`.\scripts\decrypt_backup.ps1 -EncryptedFile "D:\RescueIQEncryptedBackups\rescueiq-YYYYMMDDTHHMMSSffffffZ.ribk" -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key" -RestoreDirectory "D:\RescueIQRecovery\restore-01"`

- Decryption only creates a new isolated verified backup directory; it never changes application DB paths.
- SQLite: `python scripts/restore_backup.py "D:\RescueIQRecovery\restore-01" "D:\RescueIQRecovery\sqlite-files-01"` copies the verified three-file set into a new isolated directory and does not attach it to the running app.
- PostgreSQL: provision a new empty isolated recovery database first, then run:
  `python scripts/restore_postgres_backup.py "D:\RescueIQRecovery\restore-01" --target-database-url "<isolated-target-url>" --confirm-target "<exact-target-db-name>" --audit-file "D:\RescueIQRecovery\restore-audit-01.json"`
- PostgreSQL restore refuses a target matching the manifest's source DB name or the currently configured `RESCUEIQ_DATABASE_URL`, requires the exact target database name, checks the target is empty, and invokes `pg_restore` with `--exit-on-error --single-transaction --no-owner --no-privileges`. It never uses `--clean` or `--create`.
- Do not put a real database password directly in PowerShell command history. Use a protected process environment/PGPASSFILE or another approved libpq secret method for target credentials.
- Actual SQLite database cutover, role/ownership mapping, application reconnection and production restoration require a separately approved recovery plan. No live database is modified by the isolated SQLite restore utility.

### Recovery objectives and retention
- Proposed demo/staging target RPO: 24 hours, only if an operator completes a backup at least daily and transfers the encrypted result to separate media. This is a planning target, not a measured guarantee.
- Proposed demo/staging target RTO: 4 hours for a small database and a prepared recovery PC. This is unmeasured and depends on database size, network, operator access and key availability.
- Retain at least one recent encrypted backup plus a separate offline recovery-key copy; define longer retention only after data-owner/legal approval and available storage capacity. Do not automatically prune or overwrite backup sets.
- Record backup timestamp, database IDs, manifest checksum, encrypted file checksum, key ID, operator, and destination in a protected inventory. Never record the key itself.
- No restore drill, key-loss exercise, power-loss simulation, Windows ACL inspection or actual encryption/decryption operation has been run. Status is IMPLEMENTED IN REPOSITORY / NOT OPERATIONALLY VERIFIED.

 
### Additional safeguards
- Recovery key files are rejected when placed inside the repository, beside the source backup, or beside encrypted output. Windows key creation fails closed if current-account ACL restriction cannot be applied.
- Encrypted output is rejected if placed inside the source backup directory or repository. Temporary decrypted verification output from the PowerShell wrapper is staged under the current user's Windows temporary directory and removed after the operation; inspect for stale `.rescueiq-verify-*` directories after an interrupted run.
- PostgreSQL restore passes the password to libpq through the process environment rather than exposing the full database URL in the `pg_restore` argument list.
- The encrypted restore publication path uses staged verification and publishes the manifest last for Windows compatibility.
- These are source-level implementation statements only. No commands were run to verify the behavior; key ACLs, filesystem semantics, encryption, decryption and restore remain operationally unverified.


## 7. Backup automation, inventory, retention and recovery audit

| Capability | Status | Implementation / boundary |
|---|---|---|
| Encrypted backup job orchestration | IMPLEMENTED | `scripts/backup_orchestrator.py` sequences DB backup, manifest verification, AES-256-GCM encryption, authenticated temporary decryption verification, inventory registration and retention. |
| Duplicate job prevention | IMPLEMENTED | Exclusive lock file under the encrypted backup root. A stale lock is not automatically removed; operator inspection/recovery is required. |
| Retry and failure tracking | IMPLEMENTED | Configurable bounded attempts and retry delay; failed attempts and terminal job outcomes are appended to the recovery audit. |
| Linux/server schedule | CONFIGURATION PREPARED | Existing systemd daily persistent timer now invokes the encrypted orchestrator. The unit/timer must still be installed, configured and enabled on the target host. |
| Windows schedule | CONFIGURATION PREPARED | `scripts/register_backup_task.ps1` registers daily or weekly Task Scheduler jobs with missed-run catch-up and duplicate-instance suppression. It has not been registered on the user's PC. |
| Inventory | IMPLEMENTED | `scripts/backup_inventory.py` stores database identity, creation time, format version, encryption/key ID, size, completion, integrity, location and recovery state. Rebuilt records are UNVERIFIED until an authenticated job registers them. |
| Retention | IMPLEMENTED | Daily/weekly/monthly count windows, maximum age and optional storage cap. Retention re-authenticates each candidate, excludes unverified/incomplete records and protects the newest authenticated backup. |
| Recovery/job audit | IMPLEMENTED | Append-only JSONL events with operation ID, start/completion/failure time, operator label, integrity, decryption and restoration state. No credentials or key bytes are intentionally written. |
| Windows ACL and interruption acceptance | READY FOR OPERATIONAL VERIFICATION | Script/configuration guards are present; actual NTFS ACLs, forced termination, disk-full and Windows file-sharing behavior have not been inspected or exercised. |
| Actual encrypted backup | READY FOR OPERATIONAL VERIFICATION | Orchestrator is implemented, but no host backup has been run in this phase. |
| Isolated restoration drill | CONFIGURATION PREPARED | Existing isolated SQLite/PostgreSQL restore utilities and audit record paths are documented. No restore drill has been performed. |

### Scheduling configuration

Windows (run from a trusted PowerShell session in the repository; use a full path to the Python executable where Task Scheduler cannot resolve PATH):

```powershell
.\scripts\register_backup_task.ps1 -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key" -Frequency Daily -StartTime "02:17" -Python "C:\Path\To\Python\python.exe"
```

Use `-Frequency Weekly -DayOfWeek Sunday` for a weekly schedule. The job creates an encrypted backup and invokes guarded retention after authenticated verification. The current registration script requires an explicit `-RunAsUser`; use a dedicated non-admin account or an already-provisioned gMSA, not the registering administrator. It first resets existing explicit ACL entries, then removes inherited permissions and applies restrictive ACLs recursively to the named backup/state directories and their existing descendants, and to the key and repository `.env` file when present. It refuses reparse points under sensitive directory roots. Actual effective ACLs still require host inspection. Do not grant broad Users/Everyone access. Key and encrypted media must be stored separately where possible.

Server environment file (protect as mode 0600; do not commit):

```ini
RESCUEIQ_BACKUP_DIR=/var/backups/rescueiq
RESCUEIQ_ENCRYPTED_BACKUP_DIR=/var/backups/rescueiq-encrypted
RESCUEIQ_BACKUP_KEY_FILE=/etc/rescueiq/keys/rescueiq-backup-v1.key
RESCUEIQ_BACKUP_STATE_DIR=/var/lib/rescueiq-backup
RESCUEIQ_BACKUP_RETRIES=3
RESCUEIQ_BACKUP_RETRY_DELAY_SECONDS=60
RESCUEIQ_RETENTION_DAILY_KEEP=7
RESCUEIQ_RETENTION_WEEKLY_KEEP=4
RESCUEIQ_RETENTION_MONTHLY_KEEP=3
RESCUEIQ_RETENTION_MAX_AGE_DAYS=180
RESCUEIQ_RETENTION_MAX_STORAGE_BYTES=0
```

The systemd unit uses a daily persistent 02:17 UTC timer. Operators may override its calendar in a systemd timer drop-in to use a weekly cadence; do not run two independent schedules against the same backup root. For Windows, the Task Scheduler wrapper supports daily and weekly schedules directly. Monthly retention is a retention tier, not a monthly scheduler trigger.

### Retention and inventory safety notes

- Inventory rebuild does not decrypt or authenticate old files; it records only envelope metadata and marks integrity UNVERIFIED. Those files are ineligible for deletion until individually re-authenticated and promoted through an approved inventory workflow.
- Retention requires the recovery key, a trusted inventory and a second authenticated decrypt/manifest verification of each deletion candidate. A storage cap is a pressure trigger, not permission to remove the last known-good backup.
- The newest authenticated backup is always protected. Unknown, malformed, incomplete, duplicate or untracked files are not deleted.
- Backup job lock and per-file `.use` marker convention are checked before deletion. Recovery operators must create the matching `<backup-file>.use` marker for the full time an encrypted file is being read/restored, then remove it after completion. Never run retention concurrently with an unmarked recovery operation.
- The inventory is a local rebuildable index, not an independently tamper-proof ledger. Protect the encrypted root and audit/state directory with host ACLs and copy audit records to an independently controlled log destination as a separate operational task.
- Audit JSONL uses exclusive writer locking and append mode; filesystem administrators can still modify local files. This is not cryptographic tamper-proofing or WORM storage.

### Operational verification and recovery drill

Status: READY FOR OPERATIONAL VERIFICATION / NOT VERIFIED.

No Task Scheduler task or systemd timer was installed/enabled. No Windows ACL inspection, interruption simulation, disk-space test, real encrypted backup, decryption run, database restore, or record-level recovery drill was performed. The operator must use synthetic/non-production data and a separately provisioned empty isolated DB. Verify the manifest identity and RIBK metadata, authenticate/decrypt, restore only to an isolated target, compare expected schema/record counts, and record outcome and elapsed time. Do not restore into the live RescueIQ DB. 


### Required status vocabulary for this phase

- **NOT STARTED** — no implementation or preparation exists.
- **IMPLEMENTED** — source-level capability exists; it is not evidence of runtime operation.
- **CONFIGURATION PREPARED** — scheduler/unit/task instructions and configuration assets exist, but host installation/enablement remains.
- **READY FOR OPERATIONAL VERIFICATION** — code and runbook are prepared; safe host execution and evidence are still required.
- **VERIFIED** — reserved for a genuinely performed operation with recorded evidence. No backup/restore host operation in this phase is marked VERIFIED.
- **BLOCKED** — requires external host access, protected secrets, operator approval or an unavailable environment.


Inventory reconciliation is available as `scripts/reconcile_backup_inventory.py --encrypted-dir <encrypted-root>`. It marks missing indexed artifacts as MISSING, flags duplicate backup IDs as DUPLICATE_ID, and discovers orphaned RIBK envelopes as ENVELOPE_PRESENT / UNVERIFIED. It does not authenticate, promote or delete discovered files. Review and separately authenticate orphaned files before any eligibility change.


Windows ACL preparation is now included in `scripts/register_backup_task.ps1`: it disables inherited ACLs and grants full control to the registering Windows identity and SYSTEM on the key file, plaintext backup root, encrypted root and audit/state root. This is a configuration action performed only when an operator runs the registration script. It has not been run or inspected on the host; recovery operators who need access must be explicitly added by the owner after reviewing the access model.


## 9. Operational acceptance checkpoint — 2026-12-31

Inspection basis: PR #53 head `d1bd444b6f1cc0addce8679584875954d92a0106`, branch `feature/national-emergency-network`. The backup scripts, AES-GCM envelope, key reader/generator, inventory/retention, recovery audit, Windows Task Scheduler registration, systemd unit/timer, SQLite restore and PostgreSQL restore paths were inspected at this head. This was a source/document inspection only; no tests, runtime commands, ACL queries, scheduler changes, encryption/decryption, backup, database connection, restore, or failure simulation was run.

### Evidence status (do not infer runtime success from source presence)

| Acceptance item | Status | Evidence / blocker |
|---|---|---|
| Windows scheduled task | CONFIGURATION PREPARED | Registration script exists. It has not been run; no authorized staging Windows host/session was available to register or inspect a task. |
| Server scheduler | CONFIGURATION PREPARED | systemd service/timer exist. They have not been installed or enabled; no authorized staging server was available. |
| Execution identity | CONFIGURATION PREPARED / BLOCKED | Windows script now requires an explicit dedicated task identity (regular account or pre-provisioned gMSA) and limited run level. Account provisioning, batch-logon rights, database access and actual task principal remain unverified on a host. systemd unit specifies `rescueiq:rescueiq`; account and paths must be provisioned on an owned server. |
| Windows ACLs | BLOCKED | No access to the target Windows filesystem/ACL provider. Actual DACLs, inheritance on existing descendants, key access and recovery-operator access remain unknown. |
| Interrupted-operation behavior | IMPLEMENTED / NOT VERIFIED | Source has exclusive job lock, partial-file naming, no-overwrite publication and signal handling. Process kill, restart, disk-full and Windows file-sharing behavior have not been exercised. |
| Actual encrypted backup | BLOCKED | No authorized staging database connection, protected 32-byte key file or approved backup destination was available in this session. No backup was created. |
| AES-GCM authentication | IMPLEMENTED / NOT VERIFIED | RIBK source uses AES-256-GCM, authenticated header and tag. No encryption/decryption/authentication operation was executed. |
| Inventory and audit evidence | IMPLEMENTED / NOT VERIFIED | Inventory and JSONL audit writers exist. No real backup record or operation event was generated. |
| Isolated database restoration | BLOCKED | No selected encrypted artifact/key pair, synthetic staging database, isolated empty target or operator-approved connection credentials were supplied. No restore was attempted. |
| Recovery duration / RPO / RTO | NOT MEASURED | The 24-hour RPO and 4-hour RTO remain planning targets only. |
| PR state | OPEN / DRAFT | PR #53 remains open and unmerged. No deployment was performed. |

### Staging target and scheduling choice

The current no-purchase architecture remains Vercel Hobby + the existing Supabase project. Do not install the systemd unit on a newly purchased server or create a paid backup destination. The practical Windows path is an operator-owned PC or staging Windows host with an already-authorized Supabase/PostgreSQL connection (or the complete local SQLite database set), a protected recovery key, and a separate already-owned backup volume. The systemd assets are for an already-owned, authorized Linux staging host only.

Windows registration examples (run only on an authorized staging host from an elevated, trusted PowerShell session after the dedicated account, key path, Python path and backup volumes are provisioned):

For a dedicated domain/local user account, the script prompts with Get-Credential (do not put the password in command history):

```powershell
.\scripts\register_backup_task.ps1 -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key" -RunAsUser "DOMAIN\svc-rescueiq-backup" -Frequency Daily -StartTime "02:17" -Python "C:\Path\To\Python\python.exe" -BackupRoot "D:\RescueIQBackups" -EncryptedRoot "E:\RescueIQEncryptedBackups" -StateRoot "D:\RescueIQBackupState"
```

For an already-provisioned group Managed Service Account (gMSA), which must already be authorized on the host:

```powershell
.\scripts\register_backup_task.ps1 -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key" -RunAsUser "DOMAIN\gmsa-rescueiq-backup$" -ManagedServiceAccount -Frequency Daily -StartTime "02:17" -Python "C:\Path\To\Python\python.exe" -BackupRoot "D:\RescueIQBackups" -EncryptedRoot "E:\RescueIQEncryptedBackups" -StateRoot "D:\RescueIQBackupState"
```

The revised script requires an explicit task identity, uses a limited task run level, resets old explicit ACEs before granting that identity plus SYSTEM access to the key/configuration and recursively to the named backup/state directory trees, rejects reparse points within sensitive directory trees, and refuses to replace an existing same-named task unless `-ReplaceExisting` is explicitly supplied. A regular account's password is requested interactively; gMSA uses the service-account logon type. The operator must separately provision the account and its required "Log on as a batch job" right, confirm database/network access, and inspect the resulting effective ACLs on the host, including any ACL inheritance or access paths outside the named roots. The script resets old explicit ACL entries before applying the restricted DACL recursively. Registration still does not prove the resulting effective permissions, successful scheduled execution, or access through alternate paths.

For an already-owned Linux staging host only, install the existing service/timer after creating the `rescueiq` service account, provisioning the three protected paths, installing the virtual environment and creating the root-managed environment file. The unit has `ProtectHome=true`; keep the key under the documented `/etc/rescueiq/keys` path rather than a home directory. Example operator commands:

```bash
sudo install -d -o root -g rescueiq -m 0750 /etc/rescueiq
sudo install -d -o root -g rescueiq -m 0750 /etc/rescueiq/keys
sudo install -d -o rescueiq -g rescueiq -m 0700 /var/backups/rescueiq /var/backups/rescueiq-encrypted /var/lib/rescueiq-backup
sudo chown root:rescueiq /etc/rescueiq/backup.env
sudo chmod 0640 /etc/rescueiq/backup.env
sudo install -m 0644 deploy/systemd/rescueiq-backup.service /etc/systemd/system/
sudo install -m 0644 deploy/systemd/rescueiq-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now rescueiq-backup.timer
systemctl list-timers rescueiq-backup.timer
```

These are preparation instructions, not commands executed in this session. Do not enable the Linux schedule unless the operator has explicitly selected that host and confirmed the account, paths, database access, key custody and backup destination.

### Interruption and recovery acceptance sequence

When the authorized staging operator supplies a non-production environment, execute the acceptance sequence there and attach redacted evidence:
1. Inspect the task/service identity, schedule, retry settings, root ACLs and key ACL. Record effective permissions without copying key contents.
2. Confirm the configured database topology and expected DB identity set from environment/configuration metadata, without printing connection secrets.
3. Run one backup using the orchestrator, record start/end UTC, exit status, encrypted artifact name/size, manifest DB identities, key ID, inventory state and audit event.
4. Confirm the plaintext policy and inspect only directory/file names and metadata for cleanup. Never log database records or key material.
5. In a disposable staging copy, test graceful stop and process interruption, a controlled low-space condition, and file-lock/concurrent-run behavior. Inspect that partial artifacts remain unregistered and that the exclusive job lock prevents a second run. These failure tests are not authorized or performed here.
6. Select a completed encrypted artifact and matching key ID. Decrypt to a new isolated directory, verify the manifest and database archive, then restore only to a newly provisioned empty isolated target. Compare schema and known synthetic record counts, capture restore start/end UTC and audit output, then clean up only the disposable recovery target and temporary plaintext according to the operator's approved procedure.
7. Reconcile the inventory and confirm that the artifact is not marked restored/verified until the actual drill has completed. Preserve redacted command output and operator/time evidence.

Do not use a production Supabase database as a restore target. For a safe drill, use synthetic data in a separately provisioned staging database and a distinct target name. A backup of a live application database is not itself a restoration drill.

### Explicit blockers

- Authorized staging Windows host/session and an approved non-admin task/service identity.
- Confirmation of the actual DB backend and non-production connection details; no credentials should be pasted into chat.
- A protected AES-256 key file generated and escrowed by the operator, with the matching key retained for the drill.
- A separate, already-owned backup destination with sufficient free capacity.
- A disposable isolated restore database/host and safe synthetic expected-record baseline.
- Operator authorization to execute the backup, controlled interruption exercises and isolated restore.

Until those dependencies exist, scheduler registration, ACL inspection, actual encryption, backup execution and restoration remain unconfigured/unverified/blocked as shown above. No successful operational acceptance is claimed.


### Scheduler environment handoff refinement — 2026-12-31

Source inspection identified that Windows Task Scheduler does not inherit an interactive PowerShell session's environment, while the standalone backup entry point previously read database configuration only from process environment variables. The database backup entry point now loads the repository-local `.env` with `python-dotenv` using `override=False`: explicitly supplied service/task environment values continue to take precedence, and a local protected `.env` can supply the configured database topology when the scheduled process starts. The `.env` remains ignored by Git and must be ACL-restricted. This is a source-level configuration improvement only; no local `.env` was read, no credentials were inspected, and no scheduled job or backup was executed. The task account must still be able to read the protected `.env` and reach the selected non-production database.


The Windows registration script now also applies a restrictive ACL to a regular repository-local `.env` file when present, because the scheduled backup process may read its database configuration from that file. It rejects a reparse-point `.env` rather than following it. This protects the file for the registering identity and SYSTEM at registration time; actual effective ACLs and any pre-existing protected descendant objects still require host inspection.


### Recovery audit writer interruption hardening — 2026-12-31

Source review found that the prior exclusive-create audit lock could remain as a stale file after a hard process/host interruption and block future audit appends. The audit writer now uses an OS advisory file lock (POSIX `flock`; Windows byte-range locking through `msvcrt`) so the operating system releases the lock when the writer process exits. The persistent lock file is expected and is not itself evidence of an active writer. This change has not been runtime-tested on Windows or Linux; platform behavior remains part of staging acceptance. Inventory and retention lock files still use exclusive-create semantics and require operator inspection after a hard interruption.


### PostgreSQL isolated-restore guard refinement — 2026-12-31

The restore helper now treats a configured live database as the same target when host, port and database name match, even if a different PostgreSQL username is supplied. Its pre-restore emptiness query also checks user relations, routines, user-defined types and non-default user schemas rather than checking only common table/view/sequence relation kinds. These are source-level safety guards, not proof of a successful restore. Host aliases, proxies or alternate endpoints can still obscure physical database identity; the operator must provision a genuinely separate isolated database/project and never rely on the script as the only production safeguard. No database was contacted and no restore was run.


### Environment inspection and dedicated scheduler identity — 2026-12-31

- Inspected the available execution environment: this session is an isolated Linux container running as root, not the user's Windows host. Windows PowerShell/PowerShell Core, Windows Task Scheduler, NTFS ACL tooling, `pg_dump` and `pg_restore` are unavailable. No mounted RescueIQ repository or user Windows filesystem was exposed to this runtime.
- Read-only Supabase account listing shows an active project named RescueIQ (`gacxujtqebnqhdrrmorm`, region `ap-south-1`) and a separate inactive project. The active project is the existing RescueIQ application project; it is not identified as an approved staging project. No tables, credentials, settings or data were accessed or changed, and it will not be used for backup/restore without explicit staging designation and authorization.
- PR #53 remains open and draft on `feature/national-emergency-network`; latest inspected HEAD before this scheduler change was `b2aee45831f1900bf3d183d865f2a950d6f8b29c`.
- Source review found the prior Task Scheduler script registered under the identity running the command, rather than requiring the explicitly approved dedicated task identity.
- Updated `scripts/register_backup_task.ps1` to require `-RunAsUser`, support an interactively credentialed regular account or an already-provisioned gMSA, use limited run level, grant ACLs to the selected task identity plus SYSTEM, and refuse same-name task replacement unless `-ReplaceExisting` is explicitly provided.
- This remains CONFIGURATION PREPARED / READY FOR PROVISIONING. No Windows task was registered, no account was created, no ACL was queried or changed on a user's host, and no backup/database operation was run.


### Recovery audit JSONL delimiter correction — 2026-12-31

A source review found over-escaped newline and lock-byte literals in the recovery audit writer. They are corrected so each audit event is a separate JSONL line and the Windows advisory-lock file is initialized with a NUL byte. This is not evidence that existing audit files are valid or that Windows locking works: no existing audit data was read, no audit event was generated, and no runtime check was performed. Any audit file created by an earlier version should be preserved and inspected by the staging operator before relying on it.


## Cloud-only superseding audit — 2026-12-31

The authoritative current provider inspection is recorded in [docs/CLOUD_NATIVE_INFRASTRUCTURE_AUDIT.md](docs/CLOUD_NATIVE_INFRASTRUCTURE_AUDIT.md). This section supersedes older statements in this file that require the developer PC, Windows Task Scheduler, local ClamAV, local backup paths, local key files, or local workers for production. Those are prohibited as production dependencies and may remain only as local development artifacts.

### Confirmed provider state

- Existing Vercel project `rescueiq-command-center` exists on the Hobby team and uses Flask in `bom1`; it is not linked to `talhaali404/RescueIQ`. No duplicate project was created.
- The Vercel Git integration returned no GitHub namespace/repository, so attaching the existing unlinked project is blocked pending owner authorization of the GitHub integration in Vercel.
- Existing Supabase RescueIQ project is active in Mumbai with populated application data and 9 migration records. No data/schema was changed.
- Private bucket `rescueiq-organization-evidence` exists (10 MiB limit). The bucket/environment secret correspondence is not yet verified.
- Supabase Vault, pg_cron, pg_net, and pgcrypto are installed. Existing escalation cron runs every 30 seconds; five most recent recorded runs succeeded.
- No Supabase Edge Functions are deployed; Realtime publication has no tables; National Emergency Network tables are absent from the live public schema.
- Existing source creates Network tables through runtime initialization rather than a complete versioned PostgreSQL migration. Convert this to reviewed additive migrations before enabling the Network in production.
- Production/preview Vercel environment variable names are configured, but values were not decrypted. The per-instance ephemeral rate-limit exception is enabled in production and is not acceptable for real emergency operations.
- Supabase Security Advisor reports mutable `search_path` on `public.rescueiq_process_escalations()`; remediate through a reviewed migration, then recheck.

### Production cloud-only acceptance remains blocked

- GitHub repository connection to existing Vercel project.
- Confirmed preview/production DB separation and Transaction Pooler configuration.
- Reviewed and applied Network PostgreSQL migrations to an approved staging target, then production only after acceptance approval.
- Cloud malware scanner provider/runtime and privacy-approved credentials.
- Cloud backup schedule, independent off-site destination, KMS/key escrow, retention, and isolated restore evidence.
- Shared/global API rate limiting, Realtime auth/JWT/RLS bridge, and operational alert destinations.

No provider resource, environment variable, database object, DNS record, deployment, or production data was changed during the audit. PR #53 remains open/draft; no merge or deployment.


## Versioned Network schema preparation — 2026-12-31

- Added `migrations/postgresql/003_national_emergency_network.sql` with the 12 organization/network tables, compatibility columns, foreign keys, indexes, scan-state fail-closed defaults, and service-role-only RLS/grants.
- Updated `app.py:init_db()` so PostgreSQL/Vercel startup performs no schema DDL. Local SQLite development continues to initialize its local schema.
- The SQL file is prepared only. It has not been applied to any Supabase project. The current connected RescueIQ database is populated and has no confirmed isolated staging target; do not apply the migration there until the target is explicitly designated and backed up.
- No tests, builds, lint, security scans, migration dry-run, or runtime verification were run. No database objects or records were changed.


## Cloud-only enforcement and plan confirmation — 2026-12-31

- The connected Supabase organization plan is confirmed as Free. Provider-managed automatic database backups/PITR must not be assumed. No independent backup destination or KMS/key escrow is provisioned.
- The existing Vercel team is Hobby. This is a personal/non-commercial tier and is not an accepted production plan for real emergency organizations.
- Updated the evidence-worker README, cloud architecture document, and staging runbook to prohibit PC-dependent production scanning/backup and describe cloud-only requirements.
- Updated .env.example so local ClamAV settings are development-only; production requires an approved cloud scanner.
- Updated the upload path so deferred_local is rejected in Vercel and production. Inline scanning remains fail-closed when no scanner is configured.
- No cloud scanner provider or endpoint is configured. Production evidence uploads remain unavailable until a privacy-approved cloud scanner is implemented and provisioned.
- No provider resources, credentials, DNS, database schema/data, or deployments were changed.


## Cloud scanner integration adapter — 2026-12-31

- Added a provider-neutral authenticated HTTPS scanner adapter in organization_network.py. It rejects non-HTTPS endpoints, requires a server-only bearer token, rejects redirects, verifies response JSON and SHA-256 binding, and enforces signature freshness.
- The evidence health endpoint now checks the cloud scanner health contract when RESCUEIQ_CLOUD_SCANNER_URL is configured; otherwise local ClamAV remains available only for development.
- Added scanner provider/version/signature timestamp columns to the Network migration and local SQLite compatibility schema; upload and rescan audit metadata records the scanner identity/version where available.
- Documented the cloud scanner HTTP contract and added placeholder environment variable names to .env.example. No endpoint or token is configured and no scanner service is deployed.
- Existing deferred_local mode remains rejected in Vercel/production. Until a privacy-approved cloud scanner endpoint is provisioned, production evidence uploads fail closed.


## Cloud backup and DR design — 2026-12-31

- Added docs/CLOUD_BACKUP_AND_DISASTER_RECOVERY_DESIGN.md describing cloud-scheduled pg_dump, AES-256-GCM envelope encryption, KMS-wrapped DEKs, independent object storage, integrity-aware retention, replication, and isolated cloud restore.
- The design is architecture-only. Supabase Free has no automatic backup/PITR entitlement; no cloud job platform, independent destination, KMS, or isolated restore target is provisioned.
- No backup was created or restored. Any billable cloud runner, destination, KMS, or isolated project/branch requires explicit owner approval before provisioning.


## Shared PostgreSQL rate limiting — 2026-12-31

- Added a custom Flask-Limiter storage backend using the existing Supabase PostgreSQL connection pool and atomic fixed-window UPSERTs. Limiter keys are SHA-256 hashed before storage.
- Production with PostgreSQL now selects rescueiq-postgres:// by default; in-memory fallback is accepted only when demo mode is enabled. Existing Vercel flag alone no longer enables in-memory production limits.
- Added migrations/postgresql/004_rate_limit_storage.sql with RLS, service_role access, expiry index, and a Supabase Cron cleanup job.
- Migration not applied; backend not operationally verified. Apply only after the approved migration/backup staging gate.


## Realtime authorization and escalation function hardening — 2026-12-31

- Read-only auth inventory: 3 RescueIQ users in public.users and 0 Supabase Auth users in auth.users. The current application uses Flask sessions; no identity bridge exists for Supabase Realtime.
- Supabase Realtime publication contains no tables and no Edge Functions are deployed. Keep Realtime disabled; REST polling/SSE remains authoritative until Supabase Auth/JWT and organization RLS are integrated and tested.
- Added docs/REALTIME_AUTHORIZATION_READINESS.md documenting the staged identity migration and privacy/security requirements. No user accounts or Auth settings were changed.
- Read-only inspection confirmed public.rescueiq_process_escalations() is not SECURITY DEFINER and has no pinned function search_path. Added migration 005_harden_escalation_search_path.sql to set search_path to pg_catalog, public. Migration is prepared only; not applied.


## Vercel environment separation — 2026-12-31

- Separate production and preview RESCUEIQ_DATABASE_URL entries exist; their values were not decrypted, so actual DB isolation is unverified.
- RESCUEIQ_ENV=production and RESCUEIQ_DEMO_MODE=0 are shared across both scopes. Preview remains production-hardened, but should receive a dedicated staging profile after its DB identity is verified.
- SECRET_KEY, CRON_SECRET, and RESCUEIQ_CRON_SECRET each target both production and preview from a shared secret entry. Separate preview-only secrets should be provisioned before untrusted branch previews are enabled. No secret was read or rotated.
- Evidence S3 key entries are separately scoped per environment; bucket/endpoint settings are shared and still need mapping verification.


## Supabase RLS and Storage audit — 2026-12-31

- Read-only inventory: 16 public tables; all have RLS enabled and at least one policy; none have FORCE RLS.
- Existing public policies are backend service_role-only; no authenticated organization/membership policies exist. Do not publish Realtime or grant direct client access until those policies and the Auth bridge are implemented.
- storage.objects has RLS enabled but no policies; the existing evidence bucket is private and accessed by server-side S3-compatible credentials that bypass Storage RLS. Keep those credentials server-only.
- Vercel database connection identity was not inspected because its secret value was not decrypted. Review whether the runtime uses the postgres owner account; a dedicated least-privilege backend role is required before real emergency operations.


## Cloud-only provider reinspection — 2026-12-31 (supersedes earlier host-based status)

Inspection was read-only through the connected Vercel, Supabase, and GitHub accounts. No secrets were decrypted, no database DDL/data was changed, no Storage bucket or provider resource was created, no DNS changed, and no deployment or merge was performed.

### Vercel

- Existing project: `rescueiq-command-center` (ID `prj_JgawgZ2QPLyPBu3AtLe9fjibxrqA`) in the existing Hobby team. Do not create a duplicate.
- Framework is `flask`; project Function default region is `bom1` (Mumbai). Repository `vercel.json` sets the Flask Function maximum duration to 60 seconds and includes templates, static assets, migrations, and Python files.
- Existing project domains are attached. The latest observed deployment is READY, but its target is null; this is not evidence of a production deployment from this branch.
- Vercel Git deployment context reports zero linked Git projects for the team. The existing project is therefore not linked to `talhaali404/RescueIQ`; no PR preview automation is available. The connected tools can create a new linked project but explicitly cannot reconnect this existing unlinked project. Do not create a duplicate. Owner action required: in Vercel, authorize/install the GitHub integration and connect the existing `rescueiq-command-center` project to `talhaali404/RescueIQ`, preserving this project and its domains.
- 32 environment-variable entries are present across development, preview, and production. Names/scopes were inspected only; secret values were not decrypted. Existing names include `RESCUEIQ_DATABASE_URL`, `SECRET_KEY`, `CRON_SECRET`, `RESCUEIQ_CRON_SECRET`, Gemini, SMTP, admin bootstrap, and evidence S3 settings. Values, preview/production database identity separation, secret correctness, and actual bucket mapping remain unverified.
- `RESCUEIQ_EVIDENCE_SCAN_MODE` and `RESCUEIQ_RATE_LIMIT_STORAGE_URI` were not present in the environment-variable name inventory. `RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT` exists but its value was not read. Do not enable production until the PostgreSQL shared rate-limit backend is configured and verified.
- Project framework and region align with the source configuration. No project setting was changed.

### Supabase

- Existing project `RescueIQ` (`gacxujtqebnqhdrrmorm`) is ACTIVE_HEALTHY, PostgreSQL 17.12, region `ap-south-1` (Mumbai).
- Owning organization plan is Free. This does not include automatic provider database backups/PITR. This is a production-readiness blocker for the stated emergency-service objective unless a separate approved cloud backup solution is provisioned.
- The public schema currently contains 16 application tables. All 16 have RLS enabled; none has FORCE ROW LEVEL SECURITY. The inspected policies are backend `service_role`-only. These policies do not provide organization-aware direct-client authorization, and a service-role connection bypasses RLS. The runtime DB identity has not been inspected because the Vercel database secret was not decrypted.
- Applied migration history contains 9 entries through the existing RescueIQ core schema/security/evidence-bucket migrations. Network migrations `003`, `004`, and `005` are not recorded as applied. The live database has no Network tables in its public-table inventory. Do not apply these migrations to the populated project without an approved isolated staging target and verified backup.
- Existing bucket `rescueiq-organization-evidence` is private, has a 10 MiB size limit, and permits PDF/JPEG/PNG. It exists already; do not create a duplicate. The current app's Vercel upload limit is 3 MiB. Storage S3 credentials bypass Storage RLS and must remain server-only. Bucket/endpoint/credential correspondence in Vercel remains unverified because secret values were not read.
- An active provider-side Supabase Cron job named `rescueiq-escalation-db` runs `public.rescueiq_process_escalations()` every 30 seconds. This is an existing cloud scheduler and does not require the developer PC.
- The `supabase_realtime` publication currently contains no tables. Keep sensitive Realtime disabled until a verified Supabase Auth/JWT identity bridge and organization-scoped RLS policies exist.
- Supabase issues include a warning that `public.rescueiq_process_escalations()` has mutable `search_path`. Migration `005_harden_escalation_search_path.sql` is prepared in the feature branch but not applied. Two unused-index findings are informational; do not remove indexes without workload evidence.

### Cloud-only architecture decisions

- Windows Task Scheduler, local background workers, local ClamAV, local database backup execution, local Redis, and developer-PC filesystem paths are not production dependencies. Existing scripts/containers may remain development-only and must be clearly marked as such.
- Production malware scanning must use an approved HTTPS cloud scanner or isolated cloud scanning service. Until provisioned, uploads remain fail-closed; no evidence is approved when scanning is missing, stale, or failed.
- Production backup/export, AES-256-GCM envelope encryption, KMS key wrapping, off-site replication, retention, and isolated restore require a managed cloud job runner, independent object-storage destination, and managed KMS. None is currently provisioned. Do not implement `pg_dump` inside a Vercel request function or rely on Supabase Vault in the same project as independent disaster-recovery key escrow.
- The Supabase Free plan and Vercel Hobby plan are not accepted as the final tier for real emergency organizations or an uptime/security SLA. Any upgrade or billable third-party service requires explicit owner approval.

### Immediate Vercel owner action

Connect the existing Vercel project to the GitHub repository in the Vercel dashboard. This is an account-level integration action not exposed by the available connection tools. After the owner completes it, re-read project Git linkage, configure branch/environment separation, and verify preview deployment wiring. No deployment is authorized by this step.


## Android cloud build preparation — 2026-12-31

- Android module uses AGP 8.7.3, Kotlin 2.0.21, compile/target SDK 35, min SDK 26, and Java 17-compatible tooling.
- Added AndroidX/Gradle settings and a manual-only GitHub Actions workflow using JDK 17, Android SDK 35, and Gradle 8.9 to assemble a debug APK and upload a 7-day artifact.
- The workflow is workflow_dispatch only and was not triggered. No APK build result is claimed. Physical-device acceptance remains pending.


## Production readiness gates — 2026-12-31

- Added a cloud storage readiness check that performs a server-side HeadBucket against the configured private evidence bucket without exposing credentials.
- Added a cloud scanner readiness check requiring an authenticated HTTPS endpoint with fresh signatures.
- Production /health/ready now requires the Network migration tables, shared rate-limit table (when using PostgreSQL storage), private evidence storage connectivity, and a ready cloud scanner. Missing cloud services keep readiness at 503 rather than falsely reporting ready.
- These checks are source-only; no live health endpoint or provider service was called. The scanner endpoint is not configured and readiness is expected to remain blocked until provisioning.


## Monitoring and alerting — 2026-12-31

- Existing application alerts support Telegram/Slack/Discord webhooks, but no alert webhook or Telegram recipient credentials are configured in Vercel.
- No independent cloud monitoring/alert destination is provisioned. Vercel/Supabase dashboards are the current basic visibility only.
- Configure an owner-approved alert destination and verify actual delivery before operational acceptance. No test alert was sent.


## Cloud scanner source implementation — 2026-12-31

| Item | Status | Remaining action |
|---|---|---|
| Production DB requirement | IMPLEMENTED | Configure and verify Vercel Supabase connection without exposing credentials |
| Production local .env loading | DISABLED IN SOURCE | Verify in an authorized preview runtime |
| Production local ClamAV fallback | DISABLED IN SOURCE | Configure approved cloud scanner endpoint and token |
| Cloud scanner service | IMPLEMENTED IN SOURCE | Build in cloud CI, provision Cloud Run/Secret Manager/Artifact Registry after cost approval, then EICAR/clean acceptance |
| Signature refresh | CONFIGURATION PREPARED | Cloud Run min instance + always-allocated CPU in template; verify FreshClam health after deployment |
| Scanner endpoint ingress | BLOCKED | Approve public bearer-token ingress vs Vercel OIDC/Cloud Run IAM; do not expose scanner before auth design is accepted |

No scanner image was built or deployed. No cloud resource or secret was created.

## Cloud scanner and backup lifecycle source implementation — 2026-12-31

| Workstream | Source status | Provider/runtime status |
|---|---|---|
| Production database enforcement | IMPLEMENTED: production requires Supabase PostgreSQL; hosted production skips local .env | Vercel connection values still unverified |
| Malware scanner | IMPLEMENTED: non-root ClamAV/FreshClam HTTP scanner container, authenticated scan contract, SHA-256, 3 MiB cap, bounded concurrency, signature freshness, fail-closed | Cloud Run service, Secret Manager token, ingress/IAM, and Vercel URL/token not provisioned |
| Database backup | IMPLEMENTED: Cloud Run Job source; PostgreSQL 17 public-schema dump with exported consistent snapshot and per-table row counts | Cloud Run Job, independent GCS bucket, KMS key, Secret Manager values, and Scheduler not provisioned |
| Encryption | IMPLEMENTED: streaming AES-256-GCM, unique 12-byte nonce, wrapped random 256-bit DEK, AAD, ciphertext/plaintext hashes, KMS key version metadata | KMS key and IAM not provisioned; old key versions must remain enabled for retained artifacts |
| Backup publication | IMPLEMENTED: GCS create-only object, read-back decrypt/authentication, manifest/evidence integrity and pg_restore list before VALID marker | No backup has been executed; no VALID artifact exists |
| Retention | IMPLEMENTED: daily/weekly/monthly policy, latest recovery point protection, operation locks, audit intent/confirmation | Cloud Run Job/Scheduler and bucket retention/versioning not provisioned |
| Off-site replication | IMPLEMENTED: encrypted object copy to independent GCS bucket, destination read-back SHA, replica VALID marker, shared operation locks | Replica bucket in separate project and IAM not provisioned |
| Isolated restore | IMPLEMENTED: separate Cloud Run Job, explicit non-production target identity, empty-target guard, AES-GCM/KMS verification, evidence object restore, row-count/constraint checks and audit | No isolated target project, bucket, credentials, backup artifact or restore execution |
| Environment separation | AUDITED: 32 Vercel variables; DB/Gemini/admin entries have separate Preview/Production entries; SECRET_KEY/cron/base URL and evidence bucket config are shared | Secret rotation/splitting needs explicit approval; values were not decrypted |
| CI acceptance | PREPARED | Container build, cloud-service imports and scanner EICAR/clean smoke test still need a dedicated CI workflow and run |

### Cloud backup security boundaries

- Cloud backup includes only the application `public` schema plus the configured private evidence prefix. It deliberately does not dump Supabase-managed internal schemas.
- Backup uses an exported PostgreSQL snapshot for row counts and pg_dump consistency; use a direct or Session Pooler connection, never the transaction pooler.
- The backup DB identity must be read-only and able to see all rows under RLS (approved BYPASSRLS capability). It is separate from the application runtime DB identity.
- GCS primary and replica buckets must be in separately administered projects; KMS key administration must be separate from bucket administration. The wrapped DEK/key-version metadata stays in the encrypted envelope.
- Retention trusts only VALID markers written after successful read-back verification; it re-authenticates the newest recovery point and protects it before deletion. Restore, retention, and replication share generation-guarded per-backup operation locks.
- Restore requires an explicitly selected separate Supabase project, matching target project ref in the connection identity, and an empty public schema. It restores evidence objects into a separate private target bucket before restoring the database.
- All cloud artifacts are source templates only. No Cloud Run, GCS, KMS, Secret Manager, Cloud Scheduler, IAM, scanner, backup, replication, or restore resource was provisioned or executed.

### Vercel environment audit

See `docs/VERCEL_ENVIRONMENT_MATRIX.md`. The existing project has 32 entries. `RESCUEIQ_DATABASE_URL` has separate Preview/Production entries, but secret values were not read. `SECRET_KEY`, `CRON_SECRET`, `RESCUEIQ_CRON_SECRET`, `RESCUEIQ_PUBLIC_BASE_URL`, and evidence bucket/endpoint/region are shared across environments. Scanner and shared rate-limit variables are absent. Do not rotate or replace existing secrets without owner approval.

### Remaining owner blockers

1. Connect existing Vercel project `rescueiq-command-center` to `talhaali404/RescueIQ` through Vercel Settings → Git. No duplicate project was created.
2. Approve a Google Cloud project/provider and ongoing cost for Cloud Run, GCS, KMS, Secret Manager, Cloud Scheduler, and separate replica project.
3. Provide approved provider-side secrets through Secret Manager/Vercel UI; no credentials should be pasted into chat.
4. Provision a separate non-production Supabase project and private evidence bucket for migration, restore, RLS, and Realtime acceptance.

No tests, builds, lint, runtime acceptance, database migration, provider provisioning, deployment, or merge was performed in this source implementation increment. PR #53 remains open/draft.


## Supabase live RLS/Storage/Realtime audit — 2026-12-31

- Existing Supabase RescueIQ project is ACTIVE_HEALTHY in Mumbai on PostgreSQL 17.12.0.012. Existing application data is present; it is not an isolated staging target.
- All 16 current public tables have RLS enabled. Their only policy is a permissive `FOR ALL` policy for `service_role`; anon/authenticated have no SELECT privileges. The `postgres` and `service_role` roles have BYPASSRLS. The exact Vercel database login role was not inspected because its secret value was not decrypted.
- The Flask app uses custom BIGINT user IDs and a direct Psycopg database pool, not Supabase Auth JWTs. Therefore current RLS is backend-only and does not yet provide organization-aware tenant isolation. Network migration 003 also grants service_role access without tenant policies.
- Existing private Storage bucket `rescueiq-organization-evidence` is already provisioned, with a 10 MiB limit and PDF/JPEG/PNG MIME allowlist. No custom storage.objects policies were found; S3 credentials bypass Storage RLS and must remain server-only. Preview and Production currently share bucket configuration.
- Realtime has no custom policies and no application tables in `pg_publication_tables`; secure Supabase Realtime is not configured.
- Security Advisor reports mutable search_path for `public.rescueiq_process_escalations()`; live `pg_proc.proconfig` is NULL even though repository migration 005 exists and its version is in migration history. A new forward migration is required; no live change was made.
- Performance Advisor reports two unused indexes (informational only); Health Advisor has no findings.
- Full findings and safe next steps: `docs/SUPABASE_RLS_GAP_ANALYSIS.md`.

### Updated status corrections

| Component | Correct state |
|---|---|
| Supabase PostgreSQL | PROVISIONED; connection role and Vercel values not verified |
| Network schema | NOT APPLIED to live project; separate staging target required |
| Evidence bucket | PROVISIONED private; access/preview isolation acceptance pending |
| RLS | ENABLED but tenant-specific policy model NOT IMPLEMENTED |
| Realtime | NOT CONFIGURED; no publication tables or private-channel policies |
| Escalation function search_path | SECURITY FINDING OPEN; new forward migration required |

No SQL was changed, no migration was applied, and no existing data was modified during this audit.


## Shared rate limiting status correction — 2026-12-31

The application already implements a global PostgreSQL-backed fixed-window rate limiter. In production with Supabase PostgreSQL configured, `app.py` automatically changes the default `memory://` URI to `rescueiq-postgres://`; `rescueiq_rate_limit_storage.py` stores SHA-256 hashes of limiter keys and uses atomic PostgreSQL UPSERTs. The existing Supabase project already contains `public.rate_limit_counters` and the required index. This removes the need for a separate Redis service for rate limiting.

Status: IMPLEMENTED IN SOURCE / TABLE PROVISIONED / NOT OPERATIONALLY VERIFIED. The Vercel DB login role and cross-instance behavior have not been verified; no traffic/load test was run. Do not add `RESCUEIQ_RATE_LIMIT_STORAGE_URI` merely to activate this path—the production code selects it automatically when `RESCUEIQ_DATABASE_URL` is configured.


## Vercel project and environment review — 2026-12-31

### Existing project (no settings changed)

- Existing project found and reused for inspection: `rescueiq-command-center` (`prj_JgawgZ2QPLyPBu3AtLe9fjibxrqA`) under the existing Hobby team. No duplicate project was created.
- Framework is configured as Flask. Repository `vercel.json` declares Flask, a 60-second `app.py` function, Mumbai region `bom1`, and includes templates, static assets, migrations and Python modules. Project defaults also use `bom1`, 300-second default function timeout, and Fluid compute.
- Existing project domains include `rescueiqx.vercel.app` and `rescueiq-command-center.vercel.app`; no DNS or domain records were changed.
- Latest inspected deployment is READY but has `target=null` (not a Production target). Its Git metadata points to `talhaali404/RescueIQ`, branch `feature/national-emergency-network`, commit `de04eec554094505e2ee6cc68d9229e9cae69a2c`. This proves a Git-sourced preview deployment existed.
- Vercel's Git deployment-context lookup returned an empty `linkedProjects` list despite that deployment metadata. The current Git connection therefore needs owner-side confirmation. No linking operation was attempted because the available linking action can create/reuse a project and may trigger a preview deployment; it does not safely reconnect an existing unlinked project by name. Avoid duplicate projects and automatic deployment until the existing association is resolved.
- Existing project is marked `live=false` in the project API response. This is not proof of a production outage; the latest deployment is a ready preview deployment and no Production deployment was created in this review.

### Environment-variable inventory (names and targets only)

- `RESCUEIQ_DATABASE_URL`: separate Preview and Production entries exist; values were not decrypted. Both entries are sensitive. The actual DB login role and whether Preview uses an isolated database remain unverified.
- `RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID` and `RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY`: separate Development, Preview and Production sensitive entries exist. Values were not decrypted.
- `RESCUEIQ_EVIDENCE_STORAGE_PROVIDER`, `RESCUEIQ_EVIDENCE_S3_BUCKET`, `RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL`, `RESCUEIQ_EVIDENCE_S3_REGION`: currently shared across Development, Preview and Production. This does not prove the underlying bucket/credentials are isolated. Confirm bucket and account separation before real evidence is accepted in Preview.
- `SECRET_KEY`, `CRON_SECRET`, `RESCUEIQ_CRON_SECRET`, and `RESCUEIQ_ENV` currently target both Preview and Production. `RESCUEIQ_ENV` has value `production` for both environments. This appears to be an intentional safeguard to keep both hosted targets on PostgreSQL/production-mode behavior, but it also means Preview is treated as production by application runtime checks. Review and split only after defining the intended Preview security and database behavior; no value was changed.
- `RESCUEIQ_ALLOW_EPHEMERAL_RATE_LIMIT` is set to `1` for Preview and Production. Application code only honors this for Vercel demo mode; it does not override the production shared PostgreSQL/Redis requirement when demo mode is off. Still remove or set to `0` in Production after confirming DEMO_MODE is off and production DB rate limiting is healthy.
- Existing SMTP, Gemini, admin and gateway settings were inventoried by key/target only. Secret values were not requested, decrypted, printed, or changed. Some are Production-only and others have Preview counterparts.
- The WIF/Cloud Run variables required by `deploy/cloud-scanner/VERCEL_GCP_WIF.md` are not present in the inventory. Vercel OIDC enablement and Google WIF bindings are not yet verified.

### Current acceptance state

| Item | State |
|---|---|
| Existing project/framework | CONFIGURED; Flask |
| Function routing/runtime | CONFIGURED IN REPO; build/route behavior requires deployment verification |
| Git repository association | PARTIALLY EVIDENCED; latest deployment has Git metadata, team context reports no linked project |
| Environment variable separation | PARTIAL; DB and S3 credentials have separate targets, several shared runtime/security variables remain |
| Secret values | NOT INSPECTED; no secrets decrypted |
| WIF/OIDC | NOT CONFIGURED/VERIFIED |
| Production deployment | NOT AUTHORIZED; none initiated |
| PR #53 | OPEN; NOT MERGED |

No Vercel project settings, environment variables, domains, Git associations, or deployments were changed in this review.


## Cloud scanner release-manifest hardening — 2026-12-31

- [x] Added `deploy/cloud-scanner/render_service.py`, a no-provision/no-deploy manifest renderer for approved cloud release runners.
- [x] Renderer validates project ID, region, Artifact Registry repository, runtime service-account project ownership, and immutable SHA-256 image digest; it refuses unresolved placeholders and refuses to overwrite an existing output manifest.
- [x] Added four unit cases covering successful digest rendering, mutable-tag rejection, cross-project service-account rejection and invalid region rejection.
- [x] Added the manifest tests to Cloud Infrastructure CI and expanded the pull-request path filter to include Vercel OIDC source and tests.
- [x] Updated scanner deployment runbook to require rendering/review of an immutable digest before any future Cloud Run service replacement.
- [blocked] No Artifact Registry repository, Secret Manager secret, Cloud Run service, WIF provider, service account, or IAM binding was provisioned. Owner must approve provider/cost and supply exact GCP project/region/identities.
- [pending] Latest CI runs were repeatedly cancelled by subsequent feature-branch commits. No successful CI result is claimed for the newly added renderer tests yet.


## Evidence access isolation coverage — 2026-12-31

- [x] Reviewed evidence upload/download flow: private object storage, server-side credentials, membership/organization authorization before upload and download, scan-state gate, object size/hash verification, and authorization/scan-state recheck after storage I/O.
- [x] Added a regression test proving a user with no membership in the owning organization receives 404 when attempting to download its evidence by ID.
- [ ] Signed URL endpoint is not yet implemented. Current downloads are streamed through the authenticated Flask API after integrity verification; this is a safer current access path than exposing direct object URLs, but it does not satisfy the requested expiring signed-URL feature.
- [ ] Supabase Storage RLS remains unconfigured for app tables; server-side S3 credentials bypass Supabase Storage RLS. Keep credentials server-only and require a future bucket-specific policy/JWT integration before direct browser access.


## Auxiliary PostgreSQL connection pooling — 2026-12-31

- [x] Updated `rescueiq_db.py`, used by Drone and Butterfly modules, to lease connections from one lazy process-local psycopg pool instead of opening a new PostgreSQL TCP connection for every auxiliary operation.
- [x] On Vercel the auxiliary pool is bounded to one connection per warm function instance, with minimum size zero, five-second acquisition/connect timeouts, TLS required and server-side prepared statements disabled for Supabase transaction-pooler compatibility.
- [x] Added pool lifecycle cleanup and context-managed commit/rollback/return semantics. SQLite local-development behavior remains unchanged.
- [x] Added unit tests for pooled connection leasing, SQL placeholder translation and Vercel pool sizing; added them to Cloud Infrastructure CI and its PR path filters.
- [ ] The exact Vercel PostgreSQL login role, Supabase pooler endpoint and production connection behavior remain unverified because the database URL secret was not decrypted and no live DB connection test was authorized in this turn.
- [ ] The main Flask app pool and auxiliary module pool are separate bounded pools; total connection budget must account for both per warm Vercel instance.


## Cloud-only architecture and live provider inspection — 2026-12-31

- [x] Confirmed Vercel team plan is Hobby and the existing project has no GitHub repository link. No linking was performed because it may trigger a deployment.
- [x] Confirmed Supabase RescueIQ organization plan is Free; project is ACTIVE_HEALTHY in Mumbai, PostgreSQL 17.12.0.012.
- [x] Confirmed existing private evidence bucket `rescueiq-organization-evidence` is provisioned (10 MiB, PDF/JPEG/PNG). Preview/Production isolation remains pending.
- [x] Confirmed Supabase Cron job `rescueiq-escalation-db` is active every 30 seconds and its 10 latest inspected executions succeeded. Escalation processing is cloud-scheduled; no developer-PC scheduler is required.
- [ ] Fix the live mutable-search-path finding on `public.rescueiq_process_escalations()`; live `proconfig` remains NULL despite migration 005 history. A new forward migration and staging verification are required.
- [ ] Create an approved non-production Supabase project. The only other project is inactive and not designated for RescueIQ staging; do not use it without approval.
- [ ] Implement dedicated non-BYPASSRLS application role and BIGINT Flask-session identity bridge; current public RLS policies are service_role-only and are not organization-aware.
- [ ] Apply and verify Network schema in staging; it is not present in the live project.
- [ ] Implement Supabase Realtime private JWT bridge, publication tables and channel policies; no application publication tables or realtime policies exist yet.
- [ ] Provision GCP Cloud Run scanner, WIF, KMS, GCS primary/replica buckets, Secret Manager, Cloud Scheduler and Cloud Monitoring only after an approved GCP project and cost authorization are available.
- [ ] Verify the Vercel database role and runtime behavior without exposing/decrypting secret values.
- [ ] Isolate Preview/Production secrets and evidence storage after owner-approved secret provisioning.
- [ ] Complete Android cloud build and physical-device acceptance when a device is available.
- [ ] Run security, failure, backup, encryption and isolated restore acceptance in a non-production environment.
- [x] Added `docs/CLOUD_NATIVE_PRODUCTION_ARCHITECTURE.md` as the current source of truth. Old local-host instructions are explicitly marked historical/superseded.

### CI status

The previous Production Hardening run found 27 failures, 168 passes and 5 skips. Source/test fixes have been pushed for the identified issues, including the AES-GCM InvalidTag handling, production startup checks, Postgres-backed rate-limit expectations, SSE JSON import, realtime handler registration, valid PDF test fixtures, ClamAV signature-version preflight, backup manifest size assertions, and dependency audit upgrade to `pypdf>=7.4.2,<8`. Latest GitHub Actions runs are queued/pending; no new passing result is claimed yet. The Android workflow's legacy SDK `tools` package issue was fixed; the new build is pending.

No production migration, cloud resource provisioning, secret replacement, merge, or deployment was performed.


## Cloud backup automation boundary — 2026-12-31

The current approved footprint is the existing Vercel Hobby project plus the existing Supabase Free RescueIQ project. The full Cloud Run/GCS/KMS backup implementation in deploy/cloud-backup/ is not provisioned and is outside this footprint. Supabase Free does not provide automatic daily backups or downloadable provider backups; Vercel Hobby schedules invoke functions at most once daily but do not provide a complete PostgreSQL dump utility, durable worker, independent destination or managed KMS. The existing private evidence bucket is in the source project's failure domain and is not off-site replication.

| Backup/DR component | Current state | Next action |
|---|---|---|
| Vercel scheduled backup trigger | NOT CONFIGURED | Do not register until a complete supported export mechanism is approved and implemented |
| Full PostgreSQL export | BLOCKED | Current Vercel function does not include a supported pg_dump execution path; avoid incomplete table-only exports |
| AES-256-GCM cloud encryption | IMPLEMENTED IN GCP TEMPLATE ONLY | Needs an approved cloud execution environment and managed secret/key custody |
| Key wrapping / rotation | BLOCKED | No approved managed KMS or independent recovery-key custody |
| Private object storage | PROVISIONED for evidence only | Same Supabase project; not an independent DR destination |
| Independent replication | BLOCKED | No approved independent destination |
| Cloud retention | GCP template only | Requires a provisioned destination and validated recovery inventory |
| Isolated restore | BLOCKED | No approved isolated non-production target |
| Operational evidence | NOT STARTED | No genuine encrypted cloud backup or restore drill exists |

See docs/CLOUD_BACKUP_VERCEL_SUPABASE_LIMITS.md for the verified platform boundary and owner decision paths. Do not claim Backup & DR operational completion or Phase 1 acceptance.


## Live Supabase security advisor follow-up — 2026-12-31

A fresh Supabase Security Issues check reports one warning on public.rescueiq_process_escalations: mutable search_path. Read-only catalog inspection confirms pg_proc.proconfig is NULL. The migration history records 005_harden_escalation_search_path as applied, but the intended catalog setting is absent. Added forward migration migrations/postgresql/006_reassert_escalation_search_path.sql with a post-ALTER catalog assertion. State: CONFIGURATION PREPARED / NOT APPLIED. Do not apply to the populated production project; first designate an isolated staging database, apply the migration there, verify proconfig and rerun the Security Issues check. The live warning remains OPEN.


## Backup replica isolation source hardening — 2026-12-31

- [x] The cloud replication job now reloads actual GCS bucket metadata and refuses to run unless primary and replica buckets expose distinct, non-empty GCP project numbers.
- [x] A different bucket name in the same GCP project is no longer accepted as independent off-site replication.
- [ ] This is source-level enforcement only. No buckets, service accounts, IAM bindings, schedules or transfers were provisioned; operational replication remains BLOCKED pending independently administered projects and owner authorization.
## Live cloud update — 2026-12-31

The following source and live Supabase actions have now been completed:

- [x] Applied the National Emergency Network schema to the existing Supabase project. All twelve Network tables are present; live catalog verification confirmed FORCE RLS and a `service_role` policy on all twelve.
- [x] Reasserted `search_path = pg_catalog, public` on `public.rescueiq_process_escalations()`. Live `pg_proc.proconfig` verification passed and Supabase Security Advisor now reports zero security findings.
- [x] Updated both PostgreSQL connection adapters to transaction-locally assume `service_role` when the login can assume it; dedicated `rescueiq_app_runtime` connections remain unchanged. A rolled-back SQL check confirmed the existing `postgres` login can assume `service_role` and that the effective role sees all twelve Network policies.
- [x] Updated application readiness checks to evaluate the effective transaction role and all twelve Network table RLS/policy requirements.

Important: `service_role` bypasses RLS. This compatibility mode keeps all Network data access behind the trusted Flask backend; organization membership, role, ownership and device-token authorization remain enforced in application code. It is not database-enforced tenant isolation and must not be exposed to browser/mobile clients.

Still blocked by platform capability or acceptance requirements:

- Cloud malware scanning: no approved scanner is provisioned inside the Vercel + Supabase-only boundary. Evidence remains fail-closed; do not promote unscanned files.
- Automated independent backup/DR: Supabase Free has no managed automatic backups/PITR, and no approved independent destination/key escrow/restore target exists. Same-project backup copies are not disaster recovery.
- Android: source exists, but SDK build and physical-device acceptance have not been completed.
- Vercel: the new source commits have not been deployed, and the actual deployed runtime readiness path has not been verified.

No Vercel deployment or PR merge was performed. PR #53 remains open and draft.

## Phase 1 scope correction — 2026-12-31

Independent automated cloud backup, off-site replication, managed key escrow and disaster-recovery drills are outside Phase 1. Do not treat the Vercel Hobby + Supabase Free limitation as a Phase 1 blocker. Existing local/operator backup utilities are optional and are not an operational cloud backup service. No plan upgrade, paid service, new provider or destination is authorized by this decision.
