# RescueIQ National Emergency Network

Status: Active development on `feature/national-emergency-network`. This is an additive upgrade to the existing Flask application, not a replacement.

## Compatibility and safety principles

- Existing citizen accounts, incident records, AI triage, simulations, response teams, notifications, audit events, and dashboards remain in place.
- SQLite remains supported for local/demo use; PostgreSQL remains supported for shared deployments.
- Organization accounts are separate from citizen/admin account roles. Membership and organization status are checked on every network API request.
- Organization registration starts in `PENDING`. An administrator must review at least one approved private evidence document before activation.
- Dispatch offers are requests for an organization to respond. Acceptance is not dispatch. An administrator must explicitly confirm an accepted offer against a fresh, available unit; no external agency dispatch is sent.
- Unit availability is changed through an authorized status action. A fresh GPS update is required before marking a unit available; a confirmed busy unit can only be released through dispatch cancellation and returns offline for operator review.
- Vehicle GPS updates are accepted only from active organization members with an authorized operational role. Coordinates and accuracy are validated.
- Live vehicle locations are treated as fresh for two minutes; stale telemetry is not returned as live.
- Incident conversations are scoped to the incident and participating organization. Messages are limited to 4,000 characters and support incremental `after_id` reads; an optional Redis-backed server-sent event stream notifies connected clients of new messages.
- Browser mutations remain behind the application's existing login and CSRF protection. Device telemetry uses a narrowly scoped bearer credential, rate limits, sequence checks and token revocation; it does not accept browser-session cookies as device identity. PostgreSQL telemetry writes lock the device, unit and organization rows so credential revocation and organization suspension serialize against in-flight single/batch updates.

## New database tables

| Table | Purpose |
|---|---|
| `organizations` | Organization identity, service area, verification and review state |
| `organization_members` | User membership and organization-level role |
| `organization_units` | Agency-owned ambulance, fire, police and rescue units |
| `dispatch_requests` | Human-issued response offers and organization decisions |
| `vehicle_location_history` | Timestamped GPS telemetry |
| `network_conversations` | Incident-scoped organization conversations |
| `network_messages` | Messages exchanged in a conversation |
| `organization_evidence` | Private object keys, hashes and administrator review status for verification documents |
| `organization_unit_devices` | Revocable, unit-scoped device credentials; only token hashes are stored |
| `organization_device_telemetry_receipts` | Idempotent device telemetry acknowledgements for safe retries; latest 2,000 receipts retained per device |
| `organization_conversation_reads` | Per-user monotonic last-read cursors for incident conversations |

Tables are created additively during the existing application initialization. Existing tables and records are not dropped or rewritten.

## API surface

Authenticated network read endpoints are rate limited as well as mutation endpoints; limits are tuned per endpoint to reduce accidental polling overload and enumeration pressure. Production uses shared Redis without silently falling back to per-process memory if Redis becomes unavailable; the in-memory exception is limited to an explicitly enabled Vercel exhibition deployment.

### Organization onboarding and review

- `POST /api/network/organizations` — submit an organization for verification.
- `GET /api/network/organizations` — list the signed-in user's memberships.
- `GET /api/network/admin/organizations?status=PENDING` — administrator review queue.
- `POST /api/network/admin/organizations/<id>/review` — approve, reject, suspend or reactivate.
- `POST /api/network/organizations/<id>/evidence` - upload a bounded PDF, JPEG or PNG to configured private S3/R2 storage.
- `GET /api/network/organizations/<id>/evidence` - list authorized evidence metadata, including current malware-scan status and scan timestamp (rate limited).
- `GET /api/network/evidence/<id>/download` - stream a private document after access checks (rate limited to 30 requests per minute).
- `POST /api/network/admin/evidence/<id>/review` - approve or reject a submitted document; approval is permitted only after a clean malware scan, while administrators may reject pending evidence regardless of scan status.
- `POST /api/network/admin/evidence/<id>/rescan` - immediately marks the previous scan result `UNKNOWN` to close the approval window, then re-fetches a stored object, verifies its size and SHA-256 digest, and rescans it through ClamAV; a unique scan claim prevents an older concurrent rescan from overwriting a newer result, and infected or unverifiable objects are quarantined from downloads.
- Approval is allowed only from `PENDING`; rejection is terminal, and reactivation is allowed only from `SUSPENDED`.
- Evidence records created before malware-scan metadata was introduced are migrated to `UNKNOWN` when no scan timestamp exists; they must be rescanned before approval or organization activation.
- Organization activation and reactivation additionally require at least one `APPROVED` verification document whose current malware-scan status is `CLEAN`; a later quarantine or unknown scan state prevents either transition.

### Units and tracking

- `POST /api/network/organizations/<id>/units` — register a unit for an approved organization.
- `GET /api/network/organizations/<id>/members` — owner/admin view of organization members.
- `POST /api/network/organizations/<id>/members` — add an existing RescueIQ account with an organization role. Only the organization OWNER may assign the ADMIN role; organization ADMIN members may add non-admin roles only. This restriction is enforced by the API, not only by the portal controls.
- `PATCH /api/network/organizations/<id>/members/<user_id>` - change an active member role under owner/admin rules; only the OWNER may promote, demote or otherwise manage ADMIN memberships.
- `DELETE /api/network/organizations/<id>/members/<user_id>` - revoke membership without deleting its audit history.
- `GET /api/network/organizations/<id>/units` — list the organization's units.
- `POST /api/network/units/<id>/location` — submit a validated location update using an authenticated organization member session.
- `GET /api/network/units/<id>/devices` — list device names, status, enrollment/last-seen timestamps and the last accepted telemetry sequence for authorized organization operators (rate limited to 60 requests per minute); credential hashes and raw tokens are never returned.
- `POST /api/network/units/<id>/devices` — enroll a named field device (OWNER/ADMIN/DISPATCHER); the random bearer token is returned once in a `no-store` response and only its SHA-256 hash is stored.
- `PATCH /api/network/devices/<id>` — rename an active field device (OWNER/ADMIN/DISPATCHER); the change is audited and does not alter its credential or telemetry watermark.
- `POST /api/network/devices/<id>/rotate-token` — replace an active field-device bearer token (OWNER/ADMIN/DISPATCHER). The new token is returned once with `no-store` caching, the previous token becomes invalid, and the telemetry sequence watermark is preserved.
- `DELETE /api/network/devices/<id>` — revoke a field-device credential immediately; revoked credentials cannot be rotated.
- `GET /api/network/devices/<id>/status` — authenticate with an active device bearer token and read the server's sequence watermark, device/unit freshness timestamps and unit availability for offline-queue reconciliation. Revoked or invalid credentials receive `401`.
- `POST /api/network/devices/<id>/location` — submit device-authenticated telemetry with a monotonically increasing sequence and optional ISO-8601 capture time.
- `POST /api/network/devices/<id>/locations/batch` — submit 1–100 strictly increasing telemetry points in one bounded request. The batch is validated before writes; exact retained retries are acknowledged, conflicts are rejected, and newly accepted points advance the device watermark together. The endpoint is bearer-authenticated and rate-limited. Offline clients can queue points locally and replay them in sequence; delayed points are retained in bounded history but cannot overwrite a newer current location. Successful sequence/payload pairs are recorded as receipts, so an exact retry after a lost response returns an idempotent acknowledgement; the latest 2,000 receipts are retained per device to bound storage. A retry older than the retained window is still rejected by the sequence watermark but can no longer receive a duplicate-success acknowledgement. Reusing a retained sequence with different data is rejected.
- `POST /api/network/units/<id>/availability` - set `AVAILABLE`, `OFFLINE` or `MAINTENANCE`; `BUSY` is reserved for confirmed assignments.
- `GET /api/network/units/live` — administrator view of fresh, verified-organization unit telemetry.
- `GET /api/network/admin/organizations/<id>/units/available` - administrator list used for human confirmation of a fresh response unit.

### Dispatch and communication

- `POST /api/network/incidents/<id>/dispatch-offers` — administrator sends offers to selected approved organizations.
- `GET /api/network/dispatch-requests?organization_id=<id>` — organization reviews its offers.
- `POST /api/network/dispatch-requests/<id>/decision` — organization accepts or rejects an offer.
- `POST /api/network/dispatch-requests/<id>/confirm` - administrator confirms an accepted offer against a fresh available unit. PostgreSQL confirmation locks the offer, incident and organization rows while validating/claiming the unit, serializing confirmation against concurrent cancellation, incident closure and organization suspension.
- `POST /api/network/dispatch-requests/<id>/cancel` - administrator cancels an offer/assignment; assigned units return to `OFFLINE` for explicit operator review.
- `POST /api/network/incidents/<id>/conversations` — administrator opens an incident conversation with an approved organization.
- `GET|POST /api/network/conversations/<id>/messages` - read or send incident-scoped messages; `GET` accepts `after_id` and returns at most 100 messages. Message polling is rate limited to 120 requests per minute per configured limiter key; sending is limited to 60 per minute.
- `GET|POST /api/network/conversations/<id>/read` - read the signed-in member's last-read message cursor or advance it monotonically; receipts are scoped to the conversation and user. GET polling is limited to 120 requests per minute and POST updates to 60 per minute per configured limiter key.
- `GET /api/network/routes/estimate?incident_id=<id>&unit_id=<id>` - request a GraphHopper road-network distance/duration estimate for a fresh available unit.

## Live conversation notifications

The browser Network portal subscribes to `GET /api/network/conversations/<id>/events` using the authenticated session. The stream is authorized against current conversation membership and periodically re-checks access. Redis Pub/Sub sends only conversation and message IDs; message content is fetched through the existing REST endpoint. Configure `RESCUEIQ_REALTIME_REDIS_URL` to a shared `redis://` or `rediss://` service, or reuse `RESCUEIQ_RATE_LIMIT_STORAGE_URI` when it already points to Redis. Without shared Redis, the stream returns a configuration error and the portal continues using its REST polling fallback. This is server-sent events, not WebSockets or mobile push.

## Field-device client contract

The secure offline queue, platform credential storage, replay, conflict and acceptance-test requirements for a future field-device app are documented in [NETWORK_FIELD_DEVICE_CLIENT.md](NETWORK_FIELD_DEVICE_CLIENT.md). The server API supports queued telemetry replay, but no mobile client is included yet.

## Real-time architecture

The proposed event-gateway topology, authorization contract, voice-provider decision boundary and deployment acceptance gates are documented in [NETWORK_REALTIME_ARCHITECTURE.md](NETWORK_REALTIME_ARCHITECTURE.md). This is an architecture proposal only; it does not claim that WebSocket delivery or voice calling is implemented.

## Current limitations and next integration work

Provider-backed features are unavailable until the operator configures credentials. No demo or fallback data is returned when a provider is missing.

- `RESCUEIQ_EVIDENCE_STORAGE_PROVIDER=s3|r2|supabase` and `RESCUEIQ_EVIDENCE_S3_BUCKET` configure private evidence storage. R2 and Supabase require `RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL`. Supabase also requires the exact project region in `RESCUEIQ_EVIDENCE_S3_REGION` and its S3-compatible endpoint (`https://PROJECT_REF.storage.supabase.co/storage/v1/s3`). Generate a server-side S3 access-key pair under Supabase Storage > S3 Configuration and supply it only through the deployment secret manager. Supabase S3 access keys bypass Storage RLS and grant broad Storage access; do not use them in browser code or expose them to clients. Create the evidence bucket as private before enabling uploads. The application uses path-style S3 addressing for Supabase Storage.
- `RESCUEIQ_CLAMAV_HOST`, `RESCUEIQ_CLAMAV_PORT` (default `3310`) and `RESCUEIQ_CLAMAV_TIMEOUT` (default `10`) are required for evidence uploads. ClamAV must be reachable only over a trusted private network; uploads fail closed if scanning cannot complete.
- `RESCUEIQ_GRAPHHOPPER_API_KEY` and `RESCUEIQ_GRAPHHOPPER_PROFILE` are required for route estimates. GraphHopper time is a road-network estimate; traffic, closures and emergency access are not verified.

The application `/health/ready` endpoint also verifies that the primary, simulation and National Emergency Network database tables exist (and checks shared Redis when configured). It does not contact the evidence-storage, ClamAV or GraphHopper providers. Run `python scripts/check_network_readiness.py` after setting the provider environment variables to perform a separate read-only dependency preflight. It checks private bucket access, ClamAV PING/PONG reachability and GraphHopper key presence without printing credentials or changing data. A passing preflight is not a substitute for end-to-end upload, malware, routing, security or operational acceptance tests.

This branch still does not provide:

- A production field-device application still needs to implement encrypted local offline queues, secure token storage, retry/backoff, sequence persistence and delivery status. The API accepts replayed queued points with sequence protection; it does not itself provide a mobile app or durable client-side queue.
- Automatic scheduler provisioning and ClamAV signature-update orchestration. A bounded cron worker is now available at `scripts/rescan_organization_evidence.py`; run it from a dedicated worker/cron service with the same database, private object-storage and ClamAV environment as the web service. Example: `python scripts/rescan_organization_evidence.py --limit 50 --stale-days 30`. It rechecks UNKNOWN evidence and CLEAN evidence older than the configured age, claims records to prevent concurrent scans, verifies object size and SHA-256, and leaves failed scans blocked. QUARANTINED evidence is intentionally excluded from automatic retries and remains an administrator-controlled rescan. The worker exits non-zero when scanner/storage failures leave records UNKNOWN. A scheduler must be configured by the operator; this commit does not provision a paid cron service or update ClamAV signatures. Administrators can still manually rescan stored evidence. Operators must keep ClamAV signatures updated and isolate its TCP port on a private network.
- WebSocket delivery, mobile push notifications and voice calling are not implemented. Browser conversation updates now support Redis-backed server-sent events (SSE) when shared Redis is configured, with REST polling retained as fallback. SSE carries message-created notifications only; clients re-fetch message content through the authorized REST endpoint.
- Automatic agency-system dispatch, traffic-aware validated ETA, road closures or emergency-vehicle routing profiles.
- Agency identity verification, legal onboarding or operational agreements.
- Provider-backed upload, download and routing integration smoke tests; they require an approved private bucket and GraphHopper account key and are not run against production in this change.

Do not represent a registered organization or unit as a real emergency-service partner until independently verified. Do not use this development branch for real emergency dispatch. Production requires agency authorization, security review, data governance, monitoring, resilience and operational acceptance testing.

## Private evidence-scanner and scheduled-worker deployment

A starter container stack is provided at `deploy/evidence-worker/`:

- `Dockerfile` builds a Python 3.12 worker image and runs it as a non-root user.
- `docker-compose.yml` runs ClamAV with a persistent signature database and the scheduled evidence-rescan worker. ClamAV has no published host port; only containers on the Compose network can reach it.
- `scripts/evidence_worker_loop.py` runs the bounded rescan command on a configurable interval. A failed batch is logged and retried on the next cycle; the worker does not change UNKNOWN evidence to CLEAN when scanning fails.
- `tests/test_evidence_worker_loop.py` covers worker configuration validation.

Operator setup:

1. Provision a maintained Linux host with Docker Engine and the Compose plugin.
2. Place an operator-managed `.env` file at the repository root. Configure the PostgreSQL connection using the application's supported database variables and the private S3/R2/Supabase storage settings. Do not commit the file.
3. Start the stack from `deploy/evidence-worker/` with `docker compose up -d --build`.
4. Check `docker compose ps` and `docker compose logs -f clamav evidence-worker`. Initial ClamAV signature download can take several minutes.
5. Run `python scripts/check_network_readiness.py` in the application's runtime to check scanner and storage reachability.

**Important network boundary:** the Compose-only hostname `clamav` is reachable by the worker container, not by Vercel serverless functions. The live web application also performs an upload-time scan, so setting `RESCUEIQ_CLAMAV_HOST=clamav` in Vercel will not work. Before enabling evidence uploads in Vercel, operators must provide a private, authenticated network path from the Vercel runtime to the scanner (for example, a properly secured private connectivity/tunnel design) and set the Vercel scanner host to that reachable private endpoint. Do not publish raw ClamAV port 3310 to the public internet. Until that network path is configured and verified, evidence upload intentionally fails closed.

The Compose stack is an operational deployment template, not proof that ClamAV or S3 works in the live project. Provider-backed upload/download, scanner reachability, scheduled execution, and deletion/retention behavior must be exercised in the final end-to-end acceptance test.

