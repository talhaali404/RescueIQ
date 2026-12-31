# RescueIQ private evidence scanning stack

This stack is intended for a dedicated staging VM or private container host. It is configuration prepared, not provisioned or operationally verified by this repository change.

## Services and network

- The clamav service runs the official ClamAV image with both clamd and the FreshClam daemon enabled.
- FreshClam checks for signature updates 24 times per day and retains its database in the named clamav-signatures volume.
- The daemon listens on TCP 3310 inside the Compose private bridge. A host binding is limited to 127.0.0.1:3310 so a Flask process on the same host can connect; it is not bound to a public interface. Never change this to 0.0.0.0 or add a public firewall rule. Containerized app/worker services should use the private service name.
- evidence-worker runs the scheduled rescan process and joins the same private network. The web application must reach ClamAV through a private network or authenticated private tunnel; a hosted serverless function cannot resolve the Compose-only service name.
- The scanner is given a 4 GiB memory limit. ClamAV documentation recommends at least 3 GiB and preferably 4 GiB because signature engine reloads can temporarily increase memory use. Reserve additional host memory for the worker, OS and any colocated services.

## Required operator configuration

Create an operator-managed .env beside the repository root (never commit it) and set:

- RESCUEIQ_DATABASE_URL (or the application's supported database settings)
- RESCUEIQ_EVIDENCE_STORAGE_PROVIDER
- RESCUEIQ_EVIDENCE_S3_BUCKET
- RESCUEIQ_EVIDENCE_S3_REGION
- RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL when using R2 or Supabase
- RESCUEIQ_EVIDENCE_S3_ACCESS_KEY_ID
- RESCUEIQ_EVIDENCE_S3_SECRET_ACCESS_KEY
- RESCUEIQ_CLAMAV_HOST and RESCUEIQ_CLAMAV_PORT=3310 in the web runtime's private network
- RESCUEIQ_CLAMAV_TIMEOUT=10
- RESCUEIQ_CLAMAV_MAX_SIGNATURE_AGE_SECONDS=604800

Use a dedicated least-privilege storage identity. The storage bucket must remain private. Do not place secrets in Compose files, image layers, Git, browser variables or logs.

## Start and operate in staging

1. Provision a private Linux Docker host with Docker Engine and the Compose plugin. Allow inbound administration only from the operator's trusted network.
2. Create the private .env and restrict it to the service account (for example mode 0600).
3. Ensure the host has at least 4 GiB available for ClamAV alone, plus worker/OS headroom. A 6–8 GiB host is a practical starting point for this two-service stack, not a capacity guarantee.
4. From the repository root, run: docker compose -f deploy/evidence-worker/docker-compose.yml up -d --build
5. Check the Compose service state and logs for both daemons. Confirm FreshClam has completed an update and clamd reports ready.
6. Configure a host-based Flask process to use 127.0.0.1, or a containerized Flask process to use the private service name clamav on the shared network. Do not use a public IP or expose TCP 3310 to the internet.
7. Run the read-only scripts/check_network_readiness.py from the application runtime to check PING/PONG and signature build-date freshness. It does not upload or scan a test file.
8. Only after a separate approved staging acceptance exercise with safe test files should the component be marked operationally verified.

## Health, timeout and failure semantics

- Container health checks require both a responsive clamd PING and a running FreshClam process.
- The application readiness preflight checks clamd PING/PONG and rejects absent, unparseable, future-dated or older-than-configured signature databases.
- Evidence scanning remains fail-closed: unavailable scanner, stale signatures, timeout, malformed response or scan error must not produce a clean/approved result. Keep evidence blocked/unknown until a successful scan is persisted.
- Container restart policy is unless-stopped; Docker restarts the scanner container after process/container failure. A failed health check alone does not restart a container, so alert on unhealthy state and have the operator inspect/restart it.
- Scan timeout is bounded by RESCUEIQ_CLAMAV_TIMEOUT in the application. Increase only after measuring staging file sizes and resource behavior.
- Preserve scanner and worker logs with restricted access and bounded rotation. Never log file contents, credentials or evidence download URLs.

## FreshClam and signature safety

The official image runs FreshClam automatically. FRESHCLAM_CHECKS=24 requests checks 24 times per day; the persistent volume avoids repeated full database downloads. The readiness policy currently allows signatures no older than seven days. For emergency evidence, operators should alert well before this limit (recommended warning at 24 hours) and treat a stale database as unavailable.

## Recovery

- Inspect recent clamav container logs for DNS, mirror, database and permission failures.
- Confirm the clamav-signatures volume is mounted and writable by the image's clamav user.
- Restart the clamav service; allow signature loading to complete before resuming evidence approvals.
- Never delete the signature volume as a routine recovery action. Reinitializing databases can require a large download and temporarily leaves scanning unavailable.
- If scanner service or signature freshness is unavailable, stop approving evidence and keep the fail-closed application path in force.

## External staging acceptance still required

This repository cannot provision the VM, private network, DNS, secrets or storage credentials. It also cannot prove daemon health without operator-provided staging access. Record actual evidence for container health, FreshClam update timestamp, clamd version/signature date, clean-file acceptance, EICAR test-string detection in a controlled staging-only exercise, malformed-file rejection, timeout behavior and recovery after a scanner restart. Do not use live or real emergency evidence for these tests.
