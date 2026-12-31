# RescueIQ staging infrastructure provisioning runbook

This runbook sequences the infrastructure preparation assets in this branch. It is for a separate, non-production staging environment only. It does not authorize production DNS changes, live data migration, paid-resource creation or deployment.

## Staging topology

Recommended staging separation:

- Flask application + PostgreSQL: existing staging application runtime and database.
- ClamAV + evidence worker: private Docker host or private container network; TCP 3310 must not be public.
- Evidence objects: dedicated private S3/R2/Supabase staging bucket.
- Redis: private authenticated managed TLS endpoint for multi-host deployments, or the included internal-only Docker service for same-host staging.
- WebSocket gateway: persistent container host behind TLS/WSS reverse proxy.
- Backups: dedicated backup host/service with local verified backup set and separate encrypted Restic repository/account.
- Monitoring: independent host, separate from the application host.

Use synthetic data only until staging acceptance has been completed.

## 0. Before provisioning

1. Create a dedicated staging environment and staging-only accounts/buckets/secrets.
2. Select the hosting region and document the data-residency decision.
3. Confirm staging owner, access list, expected organization count, evidence volume, concurrent WebSocket connections, RPO and RTO.
4. Ensure no production credentials or live evidence are copied into staging.
5. Create operator-managed secret files outside Git; never use committed .env.example values as credentials.

## 1. ClamAV and evidence worker

1. Provision a private Linux Docker host with at least 4 GiB available for ClamAV alone and additional worker/OS headroom; 6–8 GiB total host RAM is an initial planning estimate.
2. Install Docker Engine and the Compose plugin.
3. Create the root .env with database and private storage settings required by the evidence worker. Set a private scanner address for the Flask runtime.
4. Start from the repository root:

   docker compose -f deploy/evidence-worker/docker-compose.yml up -d --build

5. Confirm the scanner is healthy, clamd responds to PING, FreshClam is running and signature database updates have completed. The Compose profile binds TCP 3310 to host loopback only for a host-based Flask process; containerized services use the private network.
6. Configure private network/DNS from the Flask application to the scanner. Do not publish TCP 3310.
7. Run the read-only readiness preflight from the actual Flask runtime after network connectivity is configured.
8. Do not mark the scanner operational until approved staging clean/EICAR/malformed/timeout/restart acceptance has been recorded.

See deploy/evidence-worker/README.md.

## 2. Private evidence storage

1. Create a separate staging bucket. Keep public access disabled.
2. For AWS S3, enable all Block Public Access settings, Bucket owner enforced, TLS-only bucket policy, and SSE-S3 (the current application sends AES256) or separately reviewed SSE-KMS.
3. For R2, disable public bucket access/custom domains and create a bucket-scoped API token.
4. For Supabase, create a private bucket and dedicated S3 access keys; remember S3 keys bypass Storage RLS.
5. Apply least-privilege server-only credentials and configure the required RESCUEIQ_EVIDENCE_* variables in the staging app secret store.
6. Verify provider-side encryption, access logging and retention controls with the provider.
7. Preserve existing objects. Do not migrate production evidence. Any future migration requires inventory, copy, digest verification, cutover and rollback approval.

See deploy/evidence-storage/README.md and the AWS policy template.

## 3. Persistent Redis

### Same-host private staging

1. Set REDIS_PASSWORD to a long random secret in the protected root .env.
2. Set RESCUEIQ_REALTIME_REDIS_URL to the private URL using the redis service alias and a URL-encoded password.
3. Set RESCUEIQ_RATE_LIMIT_STORAGE_URI to the selected authenticated Redis endpoint/database.
4. Start Redis:

   docker compose -f deploy/realtime-infrastructure/docker-compose.yml up -d

5. Confirm authentication, private network membership, AOF/RDB configuration and volume persistence. Redis binds to host loopback only for host-based Flask; containerized services use the internal Docker alias.

This Compose Redis profile is same-host and internal-network only; it is not TLS-enabled. Never route its plaintext connection over a public or cross-host network.

### Multi-host / hosted staging

Use a managed Redis endpoint with rediss://, TLS certificate validation, authentication and provider network allowlists. Do not expose the self-hosted Redis port publicly.

See deploy/realtime-infrastructure/README.md.

## 4. WebSocket gateway

1. Provision a persistent WebSocket-capable host and DNS name.
2. Configure the same RESCUEIQ_REALTIME_TICKET_SECRET (at least 32 random characters) in Flask and gateway secret stores.
3. Configure the shared RESCUEIQ_REALTIME_REDIS_URL and exact RESCUEIQ_REALTIME_ALLOWED_ORIGINS in both required runtimes.
4. Set RESCUEIQ_REALTIME_WS_URL to the canonical wss://HOST/ws endpoint in Flask.
5. Provision TLS certificates and configure the reverse proxy using deploy/realtime-gateway/nginx-websocket.conf. Put the map directive inside nginx http{} context.
6. Start the gateway from the repository root after the Redis network exists:

   docker compose -f deploy/realtime-gateway/docker-compose.yml up -d --build

7. Keep gateway 8080 and Redis 6379 bound only to host loopback/private Docker networks. Expose only TLS/WSS ingress through the reverse proxy.
8. Keep SSE/REST fallback enabled until WSS acceptance is complete.

See deploy/realtime-gateway/README.md.

## 5. Encrypted off-site backups

1. Configure the existing local backup job with RESCUEIQ_BACKUP_DIR=/var/backups/rescueiq and enable deploy/systemd/rescueiq-backup.timer.
2. Provision a separate remote storage account/repository and scoped credentials. Do not reuse application evidence-storage keys.
3. Install a supported Restic release on the backup host.
4. Create a Restic password file owned by the backup service account with mode 0600; keep a separate protected recovery copy.
5. Set RESTIC_REPOSITORY, RESTIC_PASSWORD_FILE, RESCUEIQ_BACKUP_DIR, RESCUEIQ_BACKUP_MAX_AGE_SECONDS=86400 and provider credentials in /etc/rescueiq/offsite-backup.env.
6. Confirm the remote repository is new and empty before running restic init once. Never initialize over an existing repository.
7. Create /var/lib/rescueiq-restic/cache with service-account ownership.
8. Enable deploy/systemd/rescueiq-offsite-backup.timer. The timer runs after the local daily backup window.
9. Configure an alert destination in the service environment. The replication job verifies the local manifest and database files before Restic encrypts and uploads; it does not prune or delete remote snapshots.
10. Enable the weekly repository-check timer. It runs restic check and verifies that a recent RescueIQ snapshot exists; schedule a full restic check --read-data during an approved off-peak window.
11. Test recovery only into a new isolated restore directory/database.

See deploy/offsite-backup/README.md.

## 6. Independent monitoring

1. Provision a separate monitoring host.
2. Install the application repository or a minimal monitor runtime and configure a canonical HTTPS base URL.
3. Install deploy/systemd/rescueiq-health-monitor.service and timer.
4. Configure alert credentials in the host secret store.
5. Verify an actual synthetic alert receipt and monitor state transitions for web, database/Redis readiness, evidence scanner/signature freshness, worker heartbeat and optional gateway readiness.

Do not run monitoring only from the same host being monitored.

## 7. Operational acceptance evidence

For each component, record:

- Staging environment and region (no secrets).
- Provider/service version and configuration revision.
- Timestamped redacted command output or provider control-plane evidence.
- Network ACL and authentication/TLS state.
- Resource utilization and monitoring thresholds.
- Clean/malware/quarantine outcomes using safe synthetic files.
- Cross-organization access-denial results.
- Redis and gateway restart/reconnect results.
- Backup snapshot, manifest verification, isolated restore result, RPO and RTO.
- Operator and reviewer sign-off.

Update INFRASTRUCTURE_READINESS.md only when evidence exists. Configuration prepared, provisioned and operationally verified are distinct states.

## Prohibited without separate approval

- No production deployment or DNS cutover.
- No production credential changes.
- No live evidence/database migration.
- No destructive restore, backup deletion or automatic Restic prune/forget.
- No PR merge.
