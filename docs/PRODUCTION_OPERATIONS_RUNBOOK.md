# RescueIQ production operations runbook

This runbook is an operator checklist, not a deployment manifest or a claim that RescueIQ is certified for live emergency dispatch. Do not expose the academic prototype as a real emergency-response service.

## 1. Deployment boundary

The repository provides a Flask WSGI entry point (`wsgi:application`), a separate escalation worker (`python worker.py`), a Render blueprint (`render.yaml`) for the web service and shared rate-limit Redis, dedicated Dockerfiles/Compose definitions for the evidence worker and realtime gateway, and systemd service/timer templates (`deploy/systemd/`) for the escalation worker, daily backups and external health monitoring. The Render blueprint does not provision the private evidence store, ClamAV scanner, persistent WebSocket gateway, evidence-worker scheduler, or backup host. The repository includes a gateway-specific TLS reverse-proxy template, but does not provide a production reverse-proxy configuration for the main Flask application or managed database provisioning. The main Flask application does not currently have a repository-provided container image. Provision and review those infrastructure components separately before deployment.

Run the web application under a maintained production WSGI server (for example Gunicorn on Linux or Waitress on Windows); never use Flask's development server in production. Run exactly one escalation worker with SQLite. With PostgreSQL, multiple workers are supported by row-level locking, but begin with one and scale only after operational testing. Manage both processes with a supervisor that restarts failures and forwards graceful shutdown signals.

A hardened Linux systemd unit for the escalation worker is provided at `deploy/systemd/rescueiq-escalation-worker.service`. It is a single worker instance, restarts on failure, forwards SIGTERM for graceful shutdown, and limits writable paths to `/var/lib/rescueiq`. Install it only after the `rescueiq` service account, environment file and persistent data directory are prepared. Set the primary and side-database paths explicitly to `/var/lib/rescueiq` so the service does not need write access inside the application checkout.

```bash
sudo install -d -o rescueiq -g rescueiq -m 0750 /var/lib/rescueiq
sudo install -d -o root -g rescueiq -m 0750 /etc/rescueiq
# Create /etc/rescueiq/rescueiq.env with the production environment values.
# Include RESCUEIQ_DB_PATH, RESCUEIQ_BUTTERFLY_DB_PATH and RESCUEIQ_DRONE_DB_PATH
# under /var/lib/rescueiq; PostgreSQL deployments also set RESCUEIQ_DATABASE_URL.
sudo chown root:rescueiq /etc/rescueiq/rescueiq.env
sudo chmod 0640 /etc/rescueiq/rescueiq.env
sudo install -m 0644 deploy/systemd/rescueiq-escalation-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now rescueiq-escalation-worker.service
sudo systemctl status rescueiq-escalation-worker.service
sudo journalctl -u rescueiq-escalation-worker.service -f
```

Keep one instance for SQLite. PostgreSQL can support multiple worker instances through row-level locking, but do not increase worker count until database connection budgets, duplicate-execution behavior and escalation latency have been verified under load. The `/health/worker` heartbeat is the independent application-level check for successful worker cycles; a running systemd process alone does not prove that escalations are processing.


Terminate HTTPS at a trusted reverse proxy or load balancer. Restrict direct access to the application and database ports. Configure proxy/client-IP trust only for known proxy hops; do not trust arbitrary client-supplied forwarded headers. HSTS is enabled by the application in production, so enable production mode only after HTTPS is working end-to-end.

## 2. Required production configuration

Set these values in the hosting provider's secret/configuration manager, not in source control, a committed file, an image layer, or logs:

- `RESCUEIQ_ENV=production`
- `RESCUEIQ_DEMO_MODE=0`
- `SECRET_KEY`: cryptographically random, at least 32 characters; keep stable across all web workers and rotate through a planned session invalidation.
- `RESCUEIQ_ADMIN_EMAIL` and `RESCUEIQ_ADMIN_PASSWORD`: unique administrator bootstrap credentials; use a long unique password and change it after first access.
- `RESCUEIQ_ADMIN_MFA_REQUIRED=1`: production defaults to requiring administrator MFA enrollment/challenge. Keep it enabled and ensure administrators can complete TOTP enrollment before opening public access.
- `RESCUEIQ_RATE_LIMIT_STORAGE_URI`: private Redis endpoint; prefer `rediss://` with certificate validation when traffic crosses an untrusted network. Require authentication and network restrictions.
- `RESCUEIQ_DATABASE_URL`: dedicated PostgreSQL database URL after migration and restore verification. Keep credentials least-privileged and rotate them.
- `RESCUEIQ_DB_POOL_MIN_SIZE=1`, `RESCUEIQ_DB_POOL_MAX_SIZE=8`, and `RESCUEIQ_DB_POOL_TIMEOUT_SECONDS=5`: bounded per-process PostgreSQL pool settings. The application lazily creates one pool inside each process, uses pooled transaction contexts, and returns connections after commit/rollback. Pool acquisition is bounded; psycopg-pool manages connection health/replacement. The maximum is per process, not per deployment: calculate `web/worker process count × max size` and keep the total below the database connection budget with capacity reserved for migrations, administration and other services. Reduce the maximum on small managed database plans; never increase it without measuring connection pressure.
- `RESCUEIQ_TRUSTED_PROXIES`: exact trusted proxy hop count (0–10); configure only after verifying the real proxy chain. The application rejects malformed or out-of-range values.
- `RESCUEIQ_MAX_PARALLEL_HASHES`: 0 selects an automatic limit capped at 8; explicit values are limited to 1–16. Each scrypt operation uses roughly 32 MB, so size this setting against the web instance's memory budget.
- `GEMINI_API_KEY`: optional; enable only if cloud analysis is required. Keep citizen consent enabled and do not send sensitive personal data to the provider.
- `RESCUEIQ_SMTP_HOST`, `RESCUEIQ_SMTP_PORT`, `RESCUEIQ_SMTP_USERNAME`, `RESCUEIQ_SMTP_PASSWORD`, `RESCUEIQ_SMTP_FROM`, `RESCUEIQ_SMTP_USE_SSL`, and `RESCUEIQ_PUBLIC_BASE_URL`: configure these together to enable email password recovery. Use STARTTLS by default or implicit TLS where the provider requires it; the public URL must be HTTPS in production. See `docs/ACCOUNT_RECOVERY.md`.

The app intentionally refuses production startup when the demo mode is enabled, the signing key is missing/too short, or shared Redis rate-limit storage is not configured. Do not reuse the README's exhibition admin credentials. A pre-existing demo account in a database is not removed merely by changing environment variables; use a fresh production database and verify the admin account list before opening access.

The core app, Butterfly Effect and Drone Rescue use the same PostgreSQL database when `RESCUEIQ_DATABASE_URL` is configured. In SQLite mode they use three separate files: `RESCUEIQ_DB_PATH`, `RESCUEIQ_BUTTERFLY_DB_PATH` and `RESCUEIQ_DRONE_DB_PATH`. The current backup utility follows this topology: one full PostgreSQL dump or all three SQLite files. Missing configured SQLite files fail the backup.

## 3. Backup policy and commands

An operator-installable systemd daily backup schedule is provided in `deploy/systemd/rescueiq-backup.service` and `deploy/systemd/rescueiq-backup.timer`. It invokes the existing backup utility, which creates a timestamped backup set, validates SQLite integrity or the PostgreSQL archive listing, publishes the manifest last, and rechecks the final published file sizes and SHA-256 digests before reporting success. The unit is a host configuration template, not an activated scheduler: install and enable it on the designated backup host, then verify the first run and alerting. The local backup unit does not copy backups off-host, encrypt them independently, prune old backups, or perform a database restore. A separate Restic replication workflow is now prepared in scripts/replicate_offsite_backup.py and deploy/systemd/rescueiq-offsite-backup.service/.timer; it verifies the local manifest and encrypts uploads before they leave the host. Provision its remote repository, password file and scoped credentials separately. Automatic pruning/retention deletion remains intentionally disabled until policy approval. Define recovery-point/recovery-time objectives with the actual operator before use. Keep backups access-controlled and never commit them to Git.

### Install the systemd schedule (Linux)

The supplied unit uses `/opt/rescueiq` as the application path, the `rescueiq` service account, and `/var/backups/rescueiq` as the backup destination. Adapt these paths and account names to the host before installation. Create `/etc/rescueiq/backup.env` owned by root and readable only by root and the backup service account (mode `0640`); set `RESCUEIQ_BACKUP_DIR=/var/backups/rescueiq` there and provide the required database settings. The backup directory must be on encrypted storage and must remain outside the repository and any web-served path. For PostgreSQL, install compatible `pg_dump` and `pg_restore` client tools on the host.

```bash
sudo install -d -o rescueiq -g rescueiq -m 0700 /var/backups/rescueiq
sudo install -d -o root -g rescueiq -m 0750 /etc/rescueiq
sudo install -m 0644 deploy/systemd/rescueiq-backup.service /etc/systemd/system/
sudo install -m 0644 deploy/systemd/rescueiq-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now rescueiq-backup.timer
systemctl list-timers rescueiq-backup.timer
sudo systemctl start rescueiq-backup.service
sudo journalctl -u rescueiq-backup.service --since today
```

The timer runs daily at 02:17 UTC with a randomized delay of up to 20 minutes and catches up after host downtime. The oneshot service has a 35-minute execution ceiling and retries failures up to three times with a five-minute delay; inspect the systemd journal and configure host-level alerting for exhausted retries. The manual start above is an initial operator-supervised execution, not a restore drill. Confirm the manifest and run `scripts/verify_backups.py` against the resulting timestamped directory. Do not enable the timer until the environment file, service account, database access, encrypted destination and off-host replication plan have been reviewed.

### PostgreSQL primary database

Use PostgreSQL's custom archive format so the backup can be checked and selectively restored:

```bash
umask 077
pg_dump --format=custom --no-owner --file="rescueiq-$(date -u +%Y%m%dT%H%M%SZ).dump" "$RESCUEIQ_DATABASE_URL"
pg_restore --list "rescueiq-YYYYMMDDTHHMMSSZ.dump" >/dev/null
```

Store the archive in encrypted off-host/object storage with restricted access. Do not put the database URL/password on the command line in shared process environments if your platform exposes process arguments; use a protected PostgreSQL service file or secret injection supported by your environment.

A successful `pg_dump` is not proof of recoverability. On a schedule, restore into a separate, isolated database using `createdb` and `pg_restore --no-owner --exit-on-error --dbname="$RESTORE_DATABASE_URL" backup.dump`. Run application smoke tests against that isolated restore, compare table counts, test login with a dedicated test account, create/read/update a test incident, and verify foreign-key constraints. Never test restores over the live database.

### SQLite local/demo databases

Stop the web process and worker before taking filesystem copies, or use SQLite's online backup API / `.backup` command to obtain a consistent snapshot while the database is active. Back up all three databases if present: `rescueiq.db`, `butterfly_effect.db`, and `drone_rescue.db`. Also back up any custom paths configured through the environment variables above.

For each copied database, run:

```bash
sqlite3 backup-file.db "PRAGMA integrity_check;"
```

The expected result is `ok`. Keep backups outside the repository and test restoring a copy to a separate path before relying on it. The isolated restore utility rechecks each staged file's size and SHA-256 digest and runs SQLite integrity checks before publishing the restored directory; it never changes configured live database paths. Do not copy only the main SQLite file while a live WAL database is active; use a consistent backup method. The repository backup utility defaults to `~/RescueIQBackups`, rejects destinations inside the repository (including symlink-resolved paths), restricts POSIX backup directories to mode `0700` and backup/manifest files to `0600`; on Windows, place the backup root on storage with ACLs limited to the backup service account and recovery operators. Never write backups to a web-served directory. File permissions/ACLs do not encrypt data: enable provider-managed or volume-level encryption at rest and restrict backup access to designated recovery operators.

## 4. Recovery and rollback

1. Declare the incident and stop writes by placing the application in maintenance mode at the proxy.
2. Preserve the current database and relevant logs for investigation; do not overwrite the only copy.
3. Restore the newest known-good backup into a new isolated database or path.
4. Run integrity checks, compare expected table counts, verify foreign keys, and smoke-test authentication, incident creation, assignment, status changes, notifications, and escalation.
5. Point a staging instance at the restored copy and verify readiness before changing production configuration.
6. Switch production only after the operator approves the recovery; retain the failed database and backup metadata for investigation.
7. Record the recovery point, restore duration, data loss window, and follow-up actions.

For a PostgreSQL migration rollback, the documented SQLite source is left unchanged by the migration utility. Keep it and an independently verified backup until PostgreSQL runtime and rollback tests have passed. The primary PostgreSQL migration does not migrate the separate simulation databases.

## 5. Monitoring and response

- Probe `GET /health/live` for process liveness, `GET /health/ready` for primary database, Butterfly SQLite, Drone SQLite, and production Redis readiness, and `GET /health/worker` for the standalone escalation worker heartbeat. The worker endpoint returns healthy only after a successful processing cycle has checked in within `RESCUEIQ_WORKER_STALE_SECONDS` (default 30 seconds; minimum 10). Run the worker as a separately supervised process. Alert on sustained readiness/worker failures; a live web process is not necessarily ready, and a ready web process does not prove the escalation worker is running.
- Collect WSGI, worker, reverse-proxy, PostgreSQL and Redis logs centrally. Restrict log access and retention; never log secrets, session cookies, API keys, database URLs, or full incident payloads.
- Alert on repeated 5xx responses, sustained 429 spikes, `/health/worker` returning 503, worker crash/restart loops, database connection exhaustion, Redis failures, disk pressure, backup failures, and missed restore drills. The application includes a rate-limited error alert handler (`alerts.py`); the external monitor below sends transition alerts through the configured Telegram or Slack/Discord-compatible webhook. Configure the alert destination in a protected environment file and verify delivery before relying on it.
- Review the authenticated `GET /api/audit-events?limit=50` endpoint for recent incident lifecycle activity. It is an application audit view, not a tamper-proof external audit archive.
- Monitor backup age and size; alert if the latest verified off-host backup exceeds the operator's recovery-point objective.
- Keep operating system, Python dependencies, WSGI server, PostgreSQL, Redis, reverse proxy, and hosting images patched. Re-run dependency audit and application tests after upgrades.


### External health monitor

The repository includes `scripts/health_monitor.py` and a systemd service/timer pair. The monitor checks the HTTPS `/health/live`, `/health/ready`, `/health/evidence` and `/health/worker` endpoints, plus an optional realtime gateway `/health/ready` endpoint. `/health/evidence` performs a bounded ClamAV PING-independent VERSION/signature freshness check and returns only a generic readiness status; it does not expose scanner host, database version or credentials. It sends alerts only when a check changes state and persists the last state under systemd's private `/var/lib/rescueiq-monitor` directory. Failed alert delivery releases its cooldown key and is retried on the next run. The monitor does not expose database credentials and does not replace provider-specific storage, ClamAV, backup, performance or physical-device acceptance checks.

Install it on an independent monitoring host (not solely on the application host, because that host cannot report its own outage). Ensure the deployed repository and virtual environment are readable by the dedicated `rescueiq-monitor` account. Create `/etc/rescueiq-monitor/monitor.env` as a root-managed file readable by the monitor group (mode `0640`) with:

```dotenv
RESCUEIQ_MONITOR_BASE_URL=https://your-rescueiq-domain.example
# Optional:
RESCUEIQ_MONITOR_GATEWAY_BASE_URL=https://your-realtime-gateway.example
RESCUEIQ_MONITOR_TIMEOUT_SECONDS=5
RESCUEIQ_ALERT_WEBHOOK_URL=
# Or configure both Telegram variables instead of the webhook:
RESCUEIQ_ALERT_TELEGRAM_TOKEN=
RESCUEIQ_ALERT_TELEGRAM_CHAT_ID=
```

Use exactly one alert destination (Telegram takes precedence if both are configured). Do not put credentials in command-line arguments or source control. Then install and enable the timer:

```bash
sudo useradd --system --home-dir /nonexistent --shell /usr/sbin/nologin rescueiq-monitor
sudo install -d -o root -g rescueiq-monitor -m 0750 /etc/rescueiq-monitor
# Create monitor.env with the values above, then restrict it:
sudo chown root:rescueiq-monitor /etc/rescueiq-monitor/monitor.env
sudo chmod 0640 /etc/rescueiq-monitor/monitor.env
sudo install -m 0644 deploy/systemd/rescueiq-health-monitor.service /etc/systemd/system/
sudo install -m 0644 deploy/systemd/rescueiq-health-monitor.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now rescueiq-health-monitor.timer
systemctl list-timers rescueiq-health-monitor.timer
sudo systemctl start rescueiq-health-monitor.service
sudo journalctl -u rescueiq-health-monitor.service --since today
```

The timer starts 30 seconds after boot and repeats approximately every 60 seconds. Confirm the initial healthy state and deliberately verify alert delivery in a controlled staging environment before depending on it. The monitor is only a probe/notification process; it does not provision monitoring infrastructure or establish a service-level objective.

## 6. Go-live gate

Do not treat the system as production-ready until an operator has completed and recorded all of the following:

- [ ] Dedicated production database and Redis provisioned with network restrictions and least-privilege credentials.
- [ ] HTTPS, proxy trust, firewall rules, and security headers independently verified.
- [ ] Demo mode disabled; no demo users or sample incidents in the production database.
- [ ] Secret values stored in a secret manager and access limited; rotation procedure documented.
- [ ] Web and escalation worker supervised separately with graceful shutdown/restart tested.
- [ ] Backups encrypted, off-host, monitored, and retained according to a written policy.
- [ ] Restore drill completed against an isolated database; measured RPO/RTO recorded.
- [ ] Monitoring, alert routing, incident ownership, and log retention configured.
- [ ] Privacy, consent, data retention/deletion, and Gemini data-sharing practices reviewed.
- [ ] Human dispatcher oversight and non-operational/academic limitations clearly communicated.

Even after these checks, this runbook does not establish safety certification, agency integration, disaster recovery certification, or suitability for real emergency dispatch.


## Evidence scanner operations and worker lifecycle

The evidence worker and ClamAV Compose definition are deployment templates, not proof that a scanner is reachable or current. Before enabling evidence uploads, provision the Compose stack on a private host, keep ClamAV port 3310 unpublished, restrict access to the private worker network, and configure the web application to reach the same scanner through a private network or authenticated tunnel. The Compose file uses the application's actual `RESCUEIQ_DATABASE_URL` setting for PostgreSQL; do not substitute a generic `DATABASE_URL`.

The official ClamAV container maintains its signature database in the persistent `clamav-signatures` volume. Confirm that freshclam can reach its configured update mirrors, monitor signature freshness and update failures, and define an operator-owned alert/escalation process. A healthy clamd ping alone does not prove that signatures are current. Do not manually edit the signature volume while clamd is running. If signature updates are stale or unavailable, treat scanning as unavailable: uploads must remain blocked and existing evidence must not be served unless its persisted scan state is CLEAN and integrity checks pass. The application now queries clamd `VERSION` before every evidence scan and requires a parseable signature-database build date. The read-only `scripts/check_network_readiness.py` preflight now checks both PING/PONG reachability and the reported signature build date against the same maximum-age setting; a PING-only healthy scanner is no longer reported as passing the ClamAV preflight. `RESCUEIQ_CLAMAV_MAX_SIGNATURE_AGE_SECONDS` defaults to 604800 seconds (7 days) and is bounded to 3600–2592000 seconds. An unrecognized version response, missing build date, future-dated database beyond five minutes, stale database or scanner timeout makes scanning unavailable; uploads fail closed and rescans remain UNKNOWN/blocked. Set the same policy in the web and evidence-worker environments. This is an application-side freshness gate, not a replacement for monitoring freshclam update success.

The rescan worker obtains the storage client through the application's process-level client cache. It deliberately does not close that shared client after each record; the dedicated worker subprocess exits after a batch and releases its connection resources at process shutdown. Keep the worker as a single scheduler instance unless a separately reviewed distributed scheduler/claim strategy is introduced. Database scan claims are lease-based, so abandoned work can be reclaimed after the configured 15-minute lease expires.

Operational acceptance must verify scanner reachability from both the web application and worker, signature-update freshness, infected-file quarantine, clean-file access, storage outage behavior, and recovery after scanner restart. These checks require provisioned private infrastructure and are not claimed as completed by repository configuration alone. A download-time object length/hash mismatch is now persisted as QUARANTINED and audited; if the document was an approved organization verification artifact, the application also suspends that organization, suspends active memberships, cancels live dispatches and takes affected BUSY units offline. The scheduled rescan worker applies the same suspension/dispatch cleanup on detection. These code paths are implemented but have not been runtime-verified.


The scheduled evidence worker waits `RESCUEIQ_EVIDENCE_WORKER_INTERVAL_SECONDS` (default 86400 seconds) after a successful batch. A failed batch or subprocess start failure uses the shorter `RESCUEIQ_EVIDENCE_WORKER_RETRY_SECONDS` delay (default 300 seconds, bounded to 30–3600). The Compose template sets a five-minute retry. This avoids leaving UNKNOWN evidence blocked until the next daily cycle after a transient scanner or storage outage. Monitor repeated batch failures and resolve the underlying provider outage; retries do not make an unavailable scanner safe to bypass.


## Staging infrastructure preparation

The ordered non-production provisioning sequence is documented in deploy/STAGING_INFRASTRUCTURE_RUNBOOK.md. The current repository assets include:

- ClamAV and FreshClam staging Compose configuration with a persistent signature volume, private-only scanner port, bounded resources and signature freshness readiness. See deploy/evidence-worker/README.md.
- Private S3/R2/Supabase evidence storage requirements, AWS private-bucket policy template, and no-public-object access model. See deploy/evidence-storage/README.md.
- Authenticated persistent Redis with AOF/RDB persistence, noeviction and an internal-only same-host Docker network. See deploy/realtime-infrastructure/README.md. For multi-host environments use managed TLS Redis (rediss://); the included self-hosted profile is not TLS-enabled across hosts.
- Persistent WebSocket gateway and TLS reverse-proxy template. See deploy/realtime-gateway/README.md and nginx-websocket.conf. Gateway port 8080 and Redis 6379 must remain private.
- Encrypted Restic off-site backup replication and a daily systemd timer. See deploy/offsite-backup/README.md. The remote repository is not initialized by the application and must be provisioned separately.

These assets are configuration preparation only. No external staging VM, bucket, Redis endpoint, gateway host, TLS certificate, Restic repository, secret or monitoring destination is provisioned by the repository. Track exact state and verification evidence in INFRASTRUCTURE_READINESS.md. Do not mark a component PROVISIONED or OPERATIONALLY VERIFIED without external evidence.


## No-purchase Vercel + Supabase deployment profile

The primary deployment target for the current project is the existing Vercel Hobby team and existing Supabase RescueIQ project. The detailed no-purchase profile, exact environment variables, Transaction Pooler guidance, private Storage setup, deferred local malware scanning, REST polling, manual backups and free-tier limits are documented in docs/VERCEL_SUPABASE_FREE_TIER_ARCHITECTURE.md.

For this profile:
- Do not provision Render, a VPS, paid Redis, a separate WebSocket host or a paid backup destination.
- Keep Redis and the separate gateway disabled; REST polling remains authoritative.
- Use Supabase shared Transaction Pooler from Vercel with one Psycopg connection per warm instance, TLS and prepared statements disabled.
- Set RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local. Evidence stays private and UNKNOWN until the local ClamAV worker scans and promotes CLEAN objects.
- Set the explicit Vercel exhibition rate-limit exception only with the understanding that memory counters are per warm function instance and are not global.
- Supabase Free has no automatic database backups/PITR; use the documented manual verified backup process and an encrypted copy to an already-owned destination.
- This profile is for a demo/controlled staging environment, not real emergency operations or an uptime/security SLA.

The Render blueprint and the private-host Redis, gateway and evidence-worker Compose stacks remain optional alternative deployment assets. They are not prerequisites for the current no-purchase target.

## 7. AES-256-GCM backup encryption and Windows recovery

The repository now includes:
- `scripts/backup_crypto.py` — RIBK v1 AES-256-GCM encryption/decryption and exclusive 256-bit key generation.
- `scripts/backup_and_encrypt.ps1` — Windows backup, manifest verification, encryption, authenticated decrypt verification and optional plaintext directory removal.
- `scripts/decrypt_backup.ps1` — Windows authenticated recovery to a new isolated directory.
- `scripts/restore_postgres_backup.py` — guarded PostgreSQL restore into a pre-created empty isolated database.
- `scripts/restore_backup.py` — SQLite restore into a new isolated directory with audit metadata.

Generate the recovery key once, in a protected location outside the repository and backup destination:

```powershell
python scripts/backup_crypto.py generate-key --output "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key"
```

Create and encrypt a complete backup:

```powershell
.\scripts\backup_and_encrypt.ps1 -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key"
```

After the wrapper has authenticated a temporary decrypted copy and verified the contained backup, it can remove the ordinary plaintext directory:

```powershell
.\scripts\backup_and_encrypt.ps1 -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key" -RemovePlaintextAfterEncryption
```

This is filesystem deletion, not guaranteed secure erasure on SSDs, snapshots, journals or synchronized folders. Ensure backup directories and key files are on ACL-restricted storage. Keep a separate offline recovery-key copy; a lost key cannot be recovered.

Decrypt to an isolated directory:

```powershell
.\scripts\decrypt_backup.ps1 -EncryptedFile "D:\RescueIQEncryptedBackups\rescueiq-<timestamp>.ribk" -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key" -RestoreDirectory "D:\RescueIQRecovery\restore-01"
```

The RIBK envelope authenticates its header as AES-GCM AAD and verifies the complete ciphertext before extraction. The extracted backup manifest, checksums and database integrity are verified before the restore directory is published. Never point this process at a live database.

For PostgreSQL, create a new empty isolated recovery database and then invoke `scripts/restore_postgres_backup.py` with `--confirm-target` equal to the exact target DB name. The helper refuses the manifest's source DB and the currently configured live RescueIQ database, checks the target is empty, and restores in one transaction without `--clean` or `--create`. For SQLite, `scripts/restore_backup.py` copies all verified files into a new directory and records `restore_audit.json`; it does not switch application paths.

The format, key management, rotation, recovery commands, proposed unmeasured RPO/RTO and operational blockers are tracked in `INFRASTRUCTURE_READINESS.md`. The source implementation has not been run or operationally verified. No database restore drill is claimed.


## 8. Automated encrypted backup scheduling and retention

The scheduled job entry point is `scripts/backup_orchestrator.py`. It creates the complete database backup using the existing topology-aware backup utility, verifies the manifest and database files, encrypts the set using the existing RIBK AES-256-GCM implementation, decrypts into a temporary private directory for authenticated integrity verification, registers the completed encrypted artifact in the inventory, and runs conservative retention. Database restoration is not part of this job.

### Windows Task Scheduler

Register a daily task (or weekly task) from an elevated/appropriately authorized PowerShell session:

```powershell
.\scripts\register_backup_task.ps1 -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key" -Frequency Daily -StartTime "02:17" -Python "C:\Path\To\Python\python.exe"
```

The task runs as the registering Windows identity. Configure and inspect NTFS ACLs so only the backup identity and designated recovery operators can access the key, plaintext backup root, encrypted root and audit/state files. Keep the recovery key on separate protected media from the encrypted backup. The registration script is prepared but has not been executed on a host.

### Server systemd

The repository unit `deploy/systemd/rescueiq-backup.service` invokes the encrypted orchestrator. The persistent timer `deploy/systemd/rescueiq-backup.timer` defaults to daily 02:17 UTC and catches up after downtime. Configure `/etc/rescueiq/backup.env` with the protected key path, separate plaintext/encrypted roots and retention values, install the unit/timer, then enable the timer. Use a timer drop-in for a weekly calendar when required. Do not install overlapping schedules against the same backup roots.

### Retention policy

Default policy retains up to 7 recent daily-window backups, 4 weekly-window backups and 3 older monthly-window backups, with a 180-day maximum age and no storage cap unless explicitly configured. The retention worker deletes only inventory records marked COMPLETE and AUTHENTICATED and re-authenticates/decrypts each candidate before deletion. It protects the newest authenticated backup at all times. A storage cap can trigger cleanup of eligible old records but cannot override the last-known-good guard. Incomplete, untracked or merely envelope-present files are never candidates.

The inventory file is `backup-inventory.json` in the encrypted backup root. A rebuild operation discovers RIBK envelopes but marks them UNVERIFIED because metadata parsing alone does not prove AES-GCM authentication. Recovery/job audit records are append-only JSONL under `RESCUEIQ_BACKUP_STATE_DIR`; protect that directory and ship records to independent controlled logging if tamper resistance is required. Local JSONL append protection is not immutable/WORM audit storage.

Configuration variables:
- `RESCUEIQ_ENCRYPTED_BACKUP_DIR` — encrypted output root (default: user home `RescueIQEncryptedBackups`).
- `RESCUEIQ_BACKUP_KEY_FILE` — protected AES-256 key path.
- `RESCUEIQ_BACKUP_RETRIES` — bounded retry attempts (default 3; maximum 5).
- `RESCUEIQ_BACKUP_RETRY_DELAY_SECONDS` — delay between attempts (default 60; maximum 3600).
- `RESCUEIQ_RETENTION_DAILY_KEEP` — daily-window count (default 7).
- `RESCUEIQ_RETENTION_WEEKLY_KEEP` — weekly-window count (default 4).
- `RESCUEIQ_RETENTION_MONTHLY_KEEP` — older-window count (default 3).
- `RESCUEIQ_RETENTION_MAX_AGE_DAYS` — age threshold (default 180).
- `RESCUEIQ_RETENTION_MAX_STORAGE_BYTES` — optional storage pressure threshold; 0 disables it.

The job uses an exclusive lock to prevent concurrent backup runs. A stale lock after power loss is intentionally not removed automatically; inspect its PID/host/time and confirm no job or restore is active before removing it manually. Recovery operators should create a sibling `.use` marker for the encrypted file while reading/restoring it so retention skips that file. Partial or failed artifacts are retained for inspection and are not registered COMPLETE.


Reconcile inventory after an interrupted host, moved backup drive or suspected file/index mismatch:

```powershell
python scripts/reconcile_backup_inventory.py --encrypted-dir "D:\RescueIQEncryptedBackups"
```

The command is read-only with respect to backup artifacts and updates only the inventory: missing files are marked MISSING, duplicate IDs become ineligible, and orphaned envelopes are recorded UNVERIFIED. It never deletes files or treats an envelope header as authenticated backup proof. Review the reconciliation output before any manual repair.


The Windows registration script also disables inherited ACLs and grants full control to the registering identity and SYSTEM on the key file, plaintext root, encrypted root and audit/state root. This does not prove the resulting ACL is correct on a particular PC. Review the ACLs after registration and explicitly grant access to designated recovery operators only if required by the approved access model.


### Cloud scheduler health signal

Use `GET /health/schedulers` to check the persisted successful-run heartbeats for evidence rescanning and SLA escalation. HTTP 200 means both have checked in within `RESCUEIQ_SCHEDULER_STALE_SECONDS` (default 180 seconds); HTTP 503 means at least one is missing/stale or the health check cannot read its state. The response intentionally exposes only scheduler status, not heartbeat timestamps or credentials. This endpoint does not verify alert delivery or replace inspection of Supabase Cron/pg_net request outcomes and application audit records.


Scheduler migration rerun note: migrations 007 and 008 remove all existing jobs with their exact owned job name before scheduling one replacement. Review the target project's Cron inventory before application; these migrations do not touch differently named jobs. They remain unapplied until the approved migration window.
