# RescueIQ Infrastructure Readiness

Repository: talhaali404/RescueIQ  
PR: #53 — feature/national-emergency-network (keep open and draft; no merge/deploy)

This tracker separates repository-side preparation from actual staging operations. A committed configuration file is not proof that an external service has been provisioned or verified. The ordered staging sequence is documented in deploy/STAGING_INFRASTRUCTURE_RUNBOOK.md.

## Status definitions

- **NOT STARTED** — no meaningful preparation exists.
- **CONFIGURATION PREPARED** — repository-side implementation/configuration exists but needs operator provisioning or review.
- **READY FOR PROVISIONING** — configuration and documented inputs are prepared; external resource creation is the remaining step.
- **PROVISIONED** — the external service exists and credentials/networking have been supplied, but acceptance has not yet been evidenced.
- **OPERATIONALLY VERIFIED** — staging acceptance evidence has been recorded for required behaviors.
- **BLOCKED** — cannot proceed without a named external dependency, credential, approval or environment.

## Readiness matrix

| Component | State | Repository evidence | External dependency / blocker |
|---|---|---|---|
| ClamAV staging scanner | READY FOR PROVISIONING | deploy/evidence-worker/docker-compose.yml; deploy/evidence-worker/README.md; scripts/check_network_readiness.py; organization_network.py fail-closed scan path; persistent signature volume; clamd and FreshClam settings; signature freshness probe | Private Linux Docker host/network, 4 GiB scanner memory plus host headroom, DNS/HTTPS egress to signature mirrors, private app-to-scanner route, scanner host env and staging acceptance |
| Private evidence storage | READY FOR PROVISIONING | Existing S3/R2/Supabase integration, private server-side upload/download, organization authorization, SHA-256 integrity, quarantine/audit lifecycle; deploy/evidence-storage/README.md; AWS bucket policy, object-only application IAM policy and cross-account evidence replication templates | Private bucket, least-privilege credentials, encryption/public-access policy, audit logging and provider acceptance |
| Persistent Redis | READY FOR PROVISIONING | deploy/realtime-infrastructure/docker-compose.yml; authenticated Redis, AOF/RDB persistence, durable volume, noeviction, private internal network and runbook | Private staging host or managed TLS Redis, secret provisioning, disk/memory monitoring and restart acceptance |
| WebSocket gateway | READY FOR PROVISIONING | realtime_gateway.py; deploy/realtime-gateway Dockerfile/Compose/README; nginx-websocket.conf; short-lived scoped tickets, Redis leases and health endpoints | Persistent host, TLS certificate/DNS, reverse proxy, shared Redis, shared ticket secret, exact HTTPS origin and monitoring |
| Encrypted off-site backups | READY FOR PROVISIONING | scripts/backup_databases.py; scripts/verify_backups.py; scripts/replicate_offsite_backup.py; scripts/check_offsite_backup_repository.py; deploy/systemd/rescueiq-offsite-backup.service/.timer and repository-check service/timer; deploy/offsite-backup/README.md | Separate remote repository/account, Restic installation and one-time repository initialization, password file, scoped remote credentials, retention/RPO/RTO approval |
| External monitoring / alerting | BLOCKED | Existing health endpoints, scripts/health_monitor.py, systemd monitor service/timer and alerts integration | Independent monitoring host, configured alert destination/credentials and actual notification evidence |
| Operational verification | BLOCKED | Readiness probes, component runbooks and explicit acceptance plans prepared | Provisioned staging stack, safe synthetic evidence, staging access and approved execution window |
| Final production acceptance | NOT STARTED | Acceptance scope recorded here and in AUTONOMOUS_PROGRESS.md | Staging verification, automated/integration/security/performance testing, DB recovery, Android device acceptance, agency/legal approvals and explicit release authorization |

## 1. ClamAV staging scanner

### Configuration files
- deploy/evidence-worker/docker-compose.yml
- deploy/evidence-worker/README.md
- scripts/check_network_readiness.py
- organization_network.py (existing scanner integration, signature freshness gate and fail-closed upload/approval path)
- scripts/evidence_worker_loop.py and scripts/rescan_organization_evidence.py (existing scheduled rescan and retry/recovery)

### Environment variables
Application runtime:
- RESCUEIQ_CLAMAV_HOST — private scanner hostname/address reachable by Flask.
- RESCUEIQ_CLAMAV_PORT=3310 — private clamd TCP port.
- RESCUEIQ_CLAMAV_TIMEOUT=10 — bounded application scan/connect timeout.
- RESCUEIQ_CLAMAV_MAX_SIGNATURE_AGE_SECONDS=604800 — maximum accepted signature age (7 days).

Scanner container:
- CLAMAV_NO_CLAMD=false
- CLAMAV_NO_FRESHCLAMD=false
- CLAMAV_NO_MILTERD=true
- CLAMD_STARTUP_TIMEOUT=1800
- FRESHCLAM_CHECKS=24
- CLAMD_CONF_TCPAddr=0.0.0.0
- CLAMD_CONF_TCPSocket=3310
- CLAMD_CONF_MaxThreads=8
- CLAMD_CONF_MaxQueue=64
- CLAMD_CONF_ReadTimeout=120
- CLAMD_CONF_CommandReadTimeout=30
- CLAMD_CONF_LogTime=yes
- CLAMD_CONF_LogClean=no
- FRESHCLAM_CONF_ConnectTimeout=30
- FRESHCLAM_CONF_ReceiveTimeout=60
- FRESHCLAM_CONF_Checks=24
- FRESHCLAM_CONF_TestDatabases=yes

Worker variables are set in Compose: daily batch interval, five-minute retry, batch size 50 and 30-day CLEAN rescan age.

### Dependencies and resources
- Dedicated private Docker host; scanner binds to host loopback 127.0.0.1:3310 for host-based Flask and private Compose networking for containerized clients; no public 3310 ingress.
- 4 GiB container memory limit for ClamAV; allow additional host memory for OS, worker and co-located services. A 6–8 GiB host is a planning starting point, not a capacity guarantee.
- Persistent Docker volume clamav-signatures.
- Outbound DNS/HTTPS access to signature mirrors.
- Private network route from the web app to scanner. A serverless runtime cannot resolve a Compose-only service name; use private network/tunnel or a scanner endpoint reachable through an approved private connectivity product.

### Security and provisioning
- Compose exposes 3310 only to its private bridge and does not publish a host port.
- Keep the signature volume persistent; do not delete it as routine recovery.
- Container health requires clamd PING and the FreshClam process. Application readiness separately verifies signature build-date freshness.
- Evidence upload/approval must fail closed on scanner unavailability, stale signatures, timeout or invalid scan response.
- Provision the host, Docker/Compose, protected operator .env, private DNS/network and scanner service; configure the Flask runtime's private scanner address.
- Use only synthetic staging data for clean/EICAR/malformed/timeout/restart acceptance.

### Verification evidence
Not performed. No staging host or credentials were available in this workflow. The service must not be described as operational.

## 2. Private evidence storage

### Existing application integration
- Providers supported: AWS S3, Cloudflare R2 and Supabase Storage S3-compatible endpoint.
- Required variables: RESCUEIQ_EVIDENCE_STORAGE_PROVIDER, RESCUEIQ_EVIDENCE_S3_BUCKET, RESCUEIQ_EVIDENCE_S3_REGION, RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL (R2/Supabase), RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID, RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY.
- Application uploads are scanned before storage; generated object keys are organization-scoped; server-side credentials are used.
- Downloads are proxied through the authorized Flask route after membership, evidence state, object metadata, byte length and actual SHA-256 checks. The browser does not receive public object URLs or presigned download URLs.
- AWS uploads explicitly request SSE-S3 AES256. R2 and Supabase encryption/public-access settings must be confirmed with the provider; keep buckets private.

### Provisioning
- Prefer a dedicated private AWS S3 bucket for reference staging, with all Block Public Access settings enabled, Bucket owner enforced, TLS-only bucket policy, SSE-S3 or reviewed SSE-KMS and scoped IAM.
- Companion policy template: deploy/evidence-storage/aws-evidence-bucket-policy.json. Replace the bucket placeholder and review before applying.
- R2 requires public access/custom domains disabled and a bucket-scoped API token.
- Supabase requires a private bucket and dedicated S3 access key; S3 keys bypass Storage RLS and must never be browser-exposed.
- Enable provider data-access audit logging and set retention only after evidence-retention policy approval.
- No live data migration is authorized. Preserve all current objects. Any future migration must inventory, copy, verify count/size/SHA-256, freeze writes for cutover, preserve rollback and never delete source objects in the migration operation.

### Verification evidence
Not performed. Need provider configuration evidence, private bucket policy, encryption mode, IAM scope, TLS-only access, audit logging, cross-organization denial, digest-mismatch quarantine and synthetic restore/copy.

## 3. Persistent Redis

### Configuration
- deploy/realtime-infrastructure/docker-compose.yml creates a Redis service on the named internal-only network rescueiq-realtime.
- No host port is published.
- Authentication is mandatory through REDIS_PASSWORD.
- AOF everysec plus periodic RDB snapshots; named redis-data volume.
- maxmemory 512 MiB, maxmemory-policy noeviction; 768 MiB container limit.
- Required application settings: RESCUEIQ_REALTIME_REDIS_URL and RESCUEIQ_RATE_LIMIT_STORAGE_URI. For hosted/multi-host environments use authenticated TLS rediss:// and provider network allowlists.

### Security and dependencies
- Same-host Compose profile uses plaintext only inside its isolated internal Docker bridge; do not route across hosts.
- For multi-host deployment use managed TLS Redis or a reviewed TLS tunnel with certificate validation.
- Keep Redis server-side only; do not expose credentials to browser code.
- PostgreSQL remains authoritative for incidents, dispatch, messages and evidence. Redis is transport/presence/rate-limit infrastructure, not an approved durable job queue.
- Monitor used memory, connected clients, rejected connections, evicted_keys (must remain zero), AOF/RDB status, rewrite duration and disk capacity.

### Verification evidence
Not performed. Need authentication/network evidence, AOF/RDB status, persistence across controlled staging restart, client reconnection and recovery/backup record.

## 4. WebSocket gateway

### Configuration
- realtime_gateway.py; deploy/realtime-gateway/Dockerfile; deploy/realtime-gateway/docker-compose.yml; deploy/realtime-gateway/nginx-websocket.conf; deploy/realtime-gateway/README.md.
- Gateway runs as non-root with read-only root filesystem, dropped capabilities, bounded CPU/memory/PIDs and rotated logs.
- Flask and gateway share RESCUEIQ_REALTIME_TICKET_SECRET (minimum 32 random characters), RESCUEIQ_REALTIME_REDIS_URL and RESCUEIQ_REALTIME_ALLOWED_ORIGINS.
- Browser endpoint: RESCUEIQ_REALTIME_WS_URL=wss://HOST/ws.
- Reverse proxy must terminate TLS, support WebSocket Upgrade, use bounded connect/read/send timeouts and expose only /ws plus restricted readiness.

### Dependencies
Persistent WebSocket-capable host, DNS/TLS certificate, reverse proxy, private Redis, server-side shared ticket secret, exact HTTPS origin allowlist and monitoring. Do not expose gateway port 8080 or Redis 6379 publicly.

### Verification evidence
Not performed. Need WSS handshake, ticket expiry/replay, revoked membership, cross-org isolation, Redis outage/reconnect, graceful shutdown and connection-capacity acceptance.

## 5. Encrypted off-site backups

### Existing local backup foundation
- scripts/backup_databases.py creates timestamped SQLite online backups or PostgreSQL custom dumps, validates SQLite/PG archive integrity, writes a SHA-256 manifest, restricts local file permissions and publishes the manifest last.
- scripts/verify_backups.py validates manifest structure, file size/digest and DB/archive integrity.
- scripts/restore_backup.py provides isolated SQLite restore into a new/empty directory; it does not overwrite live databases.

### Off-site replication preparation
- scripts/replicate_offsite_backup.py verifies the newest local backup and its timestamp (default maximum age 24 hours), then invokes Restic to encrypt and upload the backup set.
- It never initializes, forgets, prunes or deletes remote snapshots.
- deploy/systemd/rescueiq-offsite-backup.service and .timer schedule daily replication; deploy/offsite-backup/README.md documents initialization, credentials, retention and isolated recovery.
- Required: RESCUEIQ_BACKUP_DIR, RESTIC_REPOSITORY, RESTIC_PASSWORD_FILE, RESCUEIQ_BACKUP_MAX_AGE_SECONDS (3600–604800; default 86400), provider-specific credentials and alert destination.
- Restic password file must be a regular non-symlink file with no group/other permissions. Keep a separate protected recovery copy of the password.
- Remote repository must be in a separate provider account/bucket from application evidence storage. Use scoped credentials and provider versioning/immutability where approved.
- Retention/prune is intentionally not automated until legal retention and recovery policy is approved.

### Verification evidence
Not performed. No Restic binary, remote repository, password or provider credentials were provisioned. Need remote snapshot creation, manifest verification after restore, isolated PostgreSQL/SQLite recovery and measured RPO/RTO.

## 6. External monitoring and alerting

Existing health-monitor code checks web liveness/readiness, scanner/signature freshness, worker heartbeat and optional gateway readiness. Existing systemd service/timer templates and Telegram/webhook alert delivery are present. No independent monitoring host or alert destination is configured. Provision an independent host, protect alert secrets and record a real synthetic alert receipt before marking operational.

## 7. Operational verification plan (not executed)

1. ClamAV: signature build date/freshness; clean file; EICAR detection; malformed file rejection; timeout/fail-closed; restart recovery.
2. Evidence storage: private bucket/public-access block; encryption; IAM/token scope; upload/download authorization; cross-org denial; digest mismatch quarantine; retention and synthetic restore/copy.
3. Redis: authenticated private connection/TLS; persistence across controlled restart; app/gateway reconnect; noeviction and memory alarms.
4. Gateway: WSS through reverse proxy; ticket expiry/replay rejection; revoked membership closure; cross-org isolation; reconnect and graceful shutdown.
5. Backups: encrypted off-site snapshot; manifest/digest validation after isolated restore; PostgreSQL archive restore to a new staging DB; record RPO/RTO.
6. Record timestamps, software versions, redacted command output and operator identity. Do not mark OPERATIONALLY VERIFIED without actual evidence.

## 8. Final production acceptance

NOT STARTED. Requires successful staging operational verification, full automated/integration/security/performance testing, database recovery drill, evidence and realtime acceptance, dispatch concurrency validation, Android SDK/device/fleet acceptance, external monitoring, incident response, agency/legal approvals and explicit production release decision.

## Current execution boundary

Repository-side configuration and documentation are prepared. No VM, bucket, Redis endpoint, gateway host, TLS certificate, remote backup repository, credentials or external monitoring destination has been provisioned by this work. No tests, builds, lint, QA, security scans or runtime checks were run. PR #53 remains open and draft; no merge or deployment was performed.
