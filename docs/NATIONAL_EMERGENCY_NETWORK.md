# RescueIQ National Emergency Network

Status: Active development on `feature/national-emergency-network`. This is an additive upgrade to the existing Flask application, not a replacement.

## Compatibility and safety principles

- Existing citizen accounts, incident records, AI triage, simulations, response teams, notifications, audit events, and dashboards remain in place.
- SQLite remains supported for local/demo use; PostgreSQL remains supported for shared deployments.
- Organization accounts are separate from citizen/admin account roles. Membership and organization status are checked on every network API request.
- Organization registration starts in `PENDING`. An administrator must review at least one approved private evidence document before activation. Organization suspension records which memberships were active at suspension time; reactivation restores only those members and does not silently reactivate independently suspended accounts.
- Dispatch offers are requests for an organization to respond. Acceptance is not dispatch. An administrator must explicitly confirm an accepted offer against a fresh, available unit; no external agency dispatch is sent.
- Unit availability is changed through an authorized status action. A fresh GPS update is required before marking a unit available; PostgreSQL availability changes lock the organization before the unit (matching dispatch-confirmation lock order), serialize with organization suspension, require the organization to remain active in the conditional database update, and recheck the two-minute freshness condition in that same update to avoid a read-to-write timing gap; a confirmed busy unit can only be released through dispatch cancellation and returns offline for operator review.
- Vehicle GPS updates are accepted only from active organization members with an authorized operational role. Coordinates are range-checked and horizontal accuracy must be finite and no greater than 500 metres; poorer fixes are rejected rather than presented as operational telemetry.
- Live vehicle locations are treated as fresh for two minutes; stale telemetry is not returned as live.
- Incident conversations are scoped to the incident and participating organization. Messages are limited to 4,000 characters and support incremental `after_id` reads; an optional Redis-backed server-sent event stream notifies connected clients of new messages and rechecks membership/incident access on a fixed 15-second schedule even during continuous message traffic.
- Browser mutations remain behind the application's existing login and CSRF protection. Device telemetry uses a narrowly scoped bearer credential, per-device rate limits keyed by a SHA-256 token digest, sequence checks and token revocation; it does not accept browser-session cookies as device identity. PostgreSQL unit/device writes acquire organization locks before unit, membership or device locks; device operations use organization → unit → device ordering, matching availability and dispatch-confirmation lock ordering so suspension, membership revocation, credential revocation/rotation, rename, heartbeat and telemetry serialize without introducing a reverse-order lock cycle.

## New database tables

| Table | Purpose |
|---|---|
| `organizations` | Organization identity, service area, verification and review state |
| `organization_members` | User membership, organization-level role and a suspension-restore marker that preserves independently suspended memberships |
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
Supporting indexes cover organization/status lookups, response-unit availability and GPS freshness, telemetry history, dispatch assignments and admin status queues, evidence review and conversation message cursors.

## National resource analytics

The administrator analytics page includes a current inventory snapshot grouped by province and district for organizations whose verification status is ACTIVE. It counts registered units, fresh AVAILABLE units (GPS update within two minutes), BUSY units and the remaining offline/stale/other units. These counts describe only records registered in RescueIQ; they are not a census of government or national emergency capacity, do not validate agency integrations and do not guarantee operational availability. The selected incident date range does not alter this current resource snapshot.

## API surface

Authenticated network read endpoints are rate limited as well as mutation endpoints; limits are tuned per endpoint to reduce accidental polling overload and enumeration pressure. Production uses shared Redis without silently falling back to per-process memory if Redis becomes unavailable; the in-memory exception is limited to an explicitly enabled Vercel exhibition deployment.

### Organization onboarding and review

- `POST /api/network/organizations` — submit an organization for verification.
- `GET /api/network/organizations` — list the signed-in user's memberships.
- `GET /api/network/admin/organizations?status=PENDING` — administrator review queue.
- `POST /api/network/admin/organizations/<id>/review` — approve, reject, suspend or reactivate. Suspension moves active organization memberships to `SUSPENDED`; reactivation restores those memberships to `ACTIVE` after a fresh approved CLEAN verification document is confirmed. Suspension also cancels pending, accepted and confirmed Network dispatch offers in the same transaction, moves assigned BUSY units to `OFFLINE` for operator review, and records cancellation audit events. Evidence-quarantine suspension applies the same cleanup.
- `POST /api/network/organizations/<id>/evidence` - upload a bounded PDF, JPEG or PNG to configured private S3/R2 storage.
- `GET /api/network/organizations/<id>/evidence` - list authorized evidence metadata, including current malware-scan status and scan timestamp (rate limited).
- `GET /api/network/evidence/<id>/download` - return a private document only after access checks and verification of the actual bounded object bytes against the stored SHA-256 digest (rate limited to 30 requests per minute).
- `POST /api/network/admin/evidence/<id>/review` - approve or reject a submitted document; approval is permitted only after a clean malware scan, while administrators may reject pending evidence regardless of scan status.
- `POST /api/network/admin/evidence/<id>/rescan` - immediately marks the previous scan result `UNKNOWN` to close the approval window, then re-fetches a stored object, verifies object content length, stored SHA-256 metadata and the downloaded SHA-256 digest, and releases its scan claim if storage retrieval fails, and rescans it through ClamAV; a unique scan claim prevents an older concurrent rescan from overwriting a newer result, and infected or unverifiable objects are quarantined from downloads.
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
- `DELETE /api/network/devices/<id>` — revoke a field-device credential immediately; revoked credentials cannot be rotated. An active OWNER/ADMIN/DISPATCHER may revoke while the organization is active, or while the organization is suspended only if that membership was active immediately before organization suspension (the restoration marker is set); independently suspended memberships do not receive this exception.
- `GET /api/network/devices/<id>/status` — authenticate with an active device bearer token and read the server's sequence watermark, device/unit freshness timestamps and unit availability for offline-queue reconciliation. Revoked or invalid credentials receive `401`.
- `POST /api/network/devices/<id>/location` — submit device-authenticated telemetry with a monotonically increasing sequence and optional ISO-8601 capture time.
- `GET /api/network/devices/<id>/dispatches?after_id=<cursor>` — bearer-authenticated, read-only feed of confirmed assignments for the enrolled unit. It returns bounded pages of up to 20 records and a monotonic dispatch cursor; it never accepts, rejects or confirms an offer. Only already human-confirmed unit assignments are returned, and resolved incidents are excluded.
- `POST /api/network/devices/<id>/locations/batch` — submit 1–100 strictly increasing telemetry points in one bounded request. The batch is validated before writes; exact retained retries are acknowledged, conflicts are rejected, and newly accepted points advance the device watermark together. The endpoint is bearer-authenticated and rate-limited. Offline clients can queue points locally and replay them in sequence; delayed points are retained in bounded history but cannot overwrite a newer current location. Successful sequence/payload pairs are recorded as receipts, so an exact retry after a lost response returns an idempotent acknowledgement; the latest 2,000 receipts are retained per device to bound storage. A retry older than the retained window is still rejected by the sequence watermark but can no longer receive a duplicate-success acknowledgement. Reusing a retained sequence with different data is rejected.
- `POST /api/network/units/<id>/availability` - set `AVAILABLE`, `OFFLINE` or `MAINTENANCE`; `BUSY` is reserved for confirmed assignments.
- `GET /api/network/units/live` — administrator view of fresh, verified-organization unit telemetry.
- `GET /api/network/admin/organizations/<id>/units/available` - administrator list used for human confirmation of a fresh response unit.

### API collection bounds and payload validation

- Organization, membership, unit, device, live-unit, available-unit, dispatch-queue and conversation-list collection endpoints accept optional `limit` and `offset` query parameters. Most default to 500 records; evidence metadata defaults to 200, admin organization/dispatch queues default to 200, and conversation lists default to 100. Every endpoint caps page size at 500 and offsets at 1,000,000.
- Collection responses preserve their existing array field and add a `pagination` object with `limit`, `offset`, `has_more` and `next_offset`. Use `next_offset` to request subsequent pages. Ordering is deterministic within each collection. Each paginated row also adds decimal-string `id_string` and `*_id_string` companions for JavaScript-safe 64-bit identifiers; the original numeric fields remain unchanged.
- Text fields in organization review, membership, unit/device naming, dispatch offers/decisions/confirmation and conversation messages are type-checked as JSON strings. Oversized values are rejected rather than silently stringified or truncated.
- Dispatch-offer creation locks the incident lifecycle record and locks eligible organization rows in stable ID order on PostgreSQL before inserting offers. Conversation creation locks the incident and active organization records before inserting the conversation, so closure/suspension cannot race the validation-to-insert window. SQLite uses an immediate write reservation before the corresponding read/authorize/write flows; PostgreSQL retains targeted row locks.

### Dispatch and communication

- `POST /api/network/incidents/<id>/dispatch-offers` — administrator sends offers to selected approved organizations. Repeated requests do not create duplicate incident/organization offers; the response is `201` when at least one offer is new and `200` when all selected offers already exist. Inactive or missing organizations are listed in `skipped_organization_ids` so an operator can see which targets were not offered. Organizations with an existing incident offer are returned in `existing_offers` with the original request ID and status, including cancelled offers.
- `GET /api/network/dispatch-requests?organization_id=<id>` — organization reviews its offers.
- `POST /api/network/dispatch-requests/<id>/decision` — organization accepts or rejects an offer only while its incident remains active; the conditional update rejects an incident closed concurrently, and an organization-first lock serializes the decision with membership revocation and organization suspension. Exact retries with the same decision and response note return HTTP 200; conflicting decisions or notes return HTTP 409.
- `POST /api/network/dispatch-requests/<id>/confirm` - administrator confirms an accepted offer against a fresh available unit. Exact retries for the same unit and note return HTTP 200; a different assignment remains a conflict. PostgreSQL confirmation and reassignment lock incident → organization → dispatch → unit in a stable lifecycle order, serializing assignment changes against incident closure, organization suspension, unit availability changes and cancellation.
- `POST /api/network/dispatch-requests/<id>/reassign` - administrator moves a confirmed assignment to a different fresh, available unit in the same responding organization. Exact retries for the same unit and note return HTTP 200. The replacement is claimed atomically, the previous BUSY unit returns to `OFFLINE` for operator review, and the reassignment is audited; no external agency dispatch is sent.
- `POST /api/network/dispatch-requests/<id>/cancel` - administrator cancels an offer/assignment; exact retries with the same note return HTTP 200; assigned units return to `OFFLINE` for explicit operator review. Resolving an incident also cancels its pending, accepted and confirmed Network offers in the same incident-update transaction, returns any assigned BUSY unit to `OFFLINE`, and records cancellation audit events.
- `POST /api/network/incidents/<id>/conversations` — administrator opens an incident conversation with an approved organization.
- `GET|POST /api/network/conversations/<id>/messages` - read or send incident-scoped messages; `GET` accepts `after_id` and returns at most 100 messages. `POST` accepts an optional canonical UUID `Idempotency-Key`; exact retries return the original message with HTTP 200, while reusing the key with different text returns HTTP 409. The desktop portal retains the key after an uncertain network response and reuses it on retry. Message sends and read-receipt writes lock active organization membership on PostgreSQL and use an immediate SQLite write reservation, preventing revocation/suspension races. Message pages include additive `id_string` and `next_after_id_string` fields for JavaScript clients that must preserve 64-bit identifiers; the existing numeric fields remain unchanged for compatibility. Read-receipt writes accept integer or decimal-string message IDs. Message polling is rate limited to 120 requests per minute per configured limiter key; sending is limited to 60 per minute.
- `GET|POST /api/network/conversations/<id>/read` - read the signed-in member's last-read message cursor or advance it monotonically; receipts are scoped to the conversation and user. GET polling is limited to 120 requests per minute and POST updates to 60 per minute per configured limiter key.
- `GET /api/network/routes/estimate?incident_id=<id>&unit_id=<id>` - request a GraphHopper road-network distance/duration estimate for a fresh available unit. Provider redirects are disabled so the API key in the query string is not forwarded to another host; the endpoint requests identity-encoded JSON, checks the response content type and caps the body at 1 MiB before parsing.

## Live conversation notifications

The primary Vercel + Supabase free-tier profile leaves Redis and the separate WebSocket gateway unset. The browser uses authorized REST polling for conversation and dispatch updates; PostgreSQL remains authoritative. Redis-backed SSE and the HMAC-ticket WebSocket gateway remain optional self-hosted transports. Supabase Realtime Broadcast may replace polling later, but private channels must not be enabled until a secure JWT bridge for the Flask session model and organization-scoped RLS policies are implemented. Neither polling nor the current gateway provides mobile push.

## Field-device client contract

The Android field-device client starter is included under `field-device/android/`. It uses Android Keystore-backed AES-GCM storage, a bounded encrypted offline queue, explicit foreground GPS sharing, WorkManager synchronization, HTTPS-only requests, bounded response parsing, disabled redirects, and server acknowledgement reconciliation. See [field-device/README.md](../field-device/README.md) and [NETWORK_FIELD_DEVICE_CLIENT.md](NETWORK_FIELD_DEVICE_CLIENT.md). It remains an initial client implementation and has not been built or hardware-tested in this development workflow. One-time QR enrollment is implemented in the web portal and Android scanner; device attestation, production distribution/update support and fleet operations remain outstanding.

## Real-time architecture

The event-gateway topology, authorization contract, voice-provider decision boundary and deployment acceptance gates are documented in [NETWORK_REALTIME_ARCHITECTURE.md](NETWORK_REALTIME_ARCHITECTURE.md). The WebSocket gateway and short-lived ticket API are implemented in this branch, but the gateway still requires a persistent host, shared Redis, production secrets and exact trusted HTTPS origins before it can deliver production traffic. Voice calling is not implemented.

## Current limitations and next integration work

Provider-backed features are unavailable until the operator configures credentials. No demo or fallback data is returned when a provider is missing.

The primary no-purchase deployment profile is Vercel Hobby + the existing Supabase project; see docs/VERCEL_SUPABASE_FREE_TIER_ARCHITECTURE.md. For this profile, leave Redis and the separate WebSocket URL unset, use REST polling, configure Supabase private Storage server-side credentials, and set RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local. The Render blueprint remains an optional alternative deployment template and is not required.

- `RESCUEIQ_EVIDENCE_STORAGE_PROVIDER=s3|r2|supabase` and `RESCUEIQ_EVIDENCE_S3_BUCKET` configure private evidence storage. R2 and Supabase require `RESCUEIQ_EVIDENCE_S3_ENDPOINT_URL`. Supabase also requires the exact project region in `RESCUEIQ_EVIDENCE_S3_REGION` and its S3-compatible endpoint (`https://PROJECT_REF.storage.supabase.co/storage/v1/s3`). Generate a server-side S3 access-key pair under Supabase Storage > S3 Configuration and supply it only through the deployment secret manager. Supabase S3 access keys bypass Storage RLS and grant broad Storage access; do not use them in browser code or expose them to clients. Create the evidence bucket as private before enabling uploads. The application uses path-style S3 addressing for Supabase Storage.
- `RESCUEIQ_EVIDENCE_SCAN_MODE` selects `inline` (default, requires a private reachable ClamAV daemon) or `deferred_local` for Vercel + Supabase. In deferred mode uploads are stored only under a private pending prefix with `scan_status=UNKNOWN`; approval and download remain blocked until the local ClamAV worker scans the actual bytes and promotes a CLEAN object. Set `RESCUEIQ_CLAMAV_HOST=127.0.0.1` only on the local Windows scanning worker. Vercel must not be configured with a public ClamAV endpoint.
- `RESCUEIQ_GRAPHHOPPER_API_KEY` and `RESCUEIQ_GRAPHHOPPER_PROFILE` are required for route estimates. GraphHopper time is a road-network estimate; traffic, closures and emergency access are not verified.

The application `/health/ready` endpoint also verifies that the primary, simulation and National Emergency Network database tables exist (and checks shared Redis when configured). It does not contact the evidence-storage, ClamAV or GraphHopper providers. Run `python scripts/check_network_readiness.py` after setting provider environment variables to perform a separate read-only dependency preflight. It checks private bucket access, ClamAV PING/PONG reachability, GraphHopper key presence, realtime Redis connectivity, ticket-secret length, exact HTTPS-origin configuration and the optional secure WebSocket gateway URL without printing credentials or changing data. A passing preflight is not a substitute for end-to-end upload, malware, routing, security or operational acceptance tests.

This branch still does not provide:

- The Android field-device starter requires Android SDK build verification and physical-device testing, device attestation, production distribution/update support, battery/performance review and fleet operations. QR enrollment code is implemented but remains unverified on a physical device. Do not treat the starter as a production-certified emergency-services client.
- For Vercel + Supabase, ClamAV scanning is deferred to the local Windows worker because Vercel cannot reach a laptop-bound private daemon. Set `RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local`; uploads stay UNKNOWN in a private pending prefix until `scripts/run_local_evidence_scan.ps1` runs the existing bounded worker and promotes only CLEAN objects. ClamAV/FreshClam signatures update in the local scanner container. If the operator PC is offline, evidence remains blocked. The original scheduled worker and private-host Compose stack remain optional self-hosted alternatives.
- Mobile push notifications and voice calling are not implemented. Browser conversation updates support Redis-backed SSE and the optional WebSocket gateway, with REST polling retained as fallback. Both realtime transports carry message-created notification IDs only; clients re-fetch message content through the authorized REST endpoint. The gateway must be deployed separately before WebSocket delivery is available in production.
- Automatic agency-system dispatch, traffic-aware validated ETA, road closures or emergency-vehicle routing profiles.
- Agency identity verification, legal onboarding or operational agreements.
- Provider-backed upload, download and routing integration smoke tests; they require an approved private bucket and GraphHopper account key and are not run against production in this change.

Do not represent a registered organization or unit as a real emergency-service partner until independently verified. Do not use this development branch for real emergency dispatch. Production requires agency authorization, security review, data governance, monitoring, resilience and operational acceptance testing.

## Private evidence-scanner and scheduled-worker deployment

For the Vercel + Supabase free-tier profile, use `deploy/evidence-worker/docker-compose.vercel-local.yml` and `scripts/run_local_evidence_scan.ps1`. This runs ClamAV only on the operator's Windows PC, bound to 127.0.0.1, and scans pending objects from the private Supabase bucket. See `deploy/evidence-worker/README.md`.

The original private-host container stack is an optional self-hosted alternative at `deploy/evidence-worker/`:

- `Dockerfile` builds a Python 3.12 worker image and runs it as a non-root user.
- `docker-compose.yml` runs ClamAV with a persistent signature database and the scheduled evidence-rescan worker. ClamAV has no published host port; only containers on the Compose network can reach it. Both services use a minimal init process, bounded resources and rotated logs; the worker is read-only, non-root, drops capabilities and disables privilege escalation.
- `scripts/evidence_worker_loop.py` runs the bounded rescan command on a configurable interval. A failed batch is logged and retried on the next cycle; the worker does not change UNKNOWN evidence to CLEAN when scanning fails. SIGTERM/SIGINT stop future batches and interrupt the idle wait, while an active batch is allowed to finish and release its scan claims. Compose allows up to 30 minutes for graceful worker shutdown.
- `tests/test_evidence_worker_loop.py` covers worker configuration validation.

Operator setup:

1. Provision a maintained Linux host with Docker Engine and the Compose plugin.
2. Place an operator-managed `.env` file at the repository root. Configure the PostgreSQL connection using the application's supported database variables and the private S3/R2/Supabase storage settings. Do not commit the file.
3. Start the stack from `deploy/evidence-worker/` with `docker compose up -d --build`.
4. Check `docker compose ps` and `docker compose logs -f clamav evidence-worker`. Initial ClamAV signature download can take several minutes.
5. Run `python scripts/check_network_readiness.py` in the application's runtime to check scanner and storage reachability.

**Important network boundary:** Vercel does not reach the local ClamAV daemon. Set `RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local`; the upload route stores files privately as UNKNOWN and blocks approval/download until the local Windows worker scans and promotes a CLEAN object. Never publish raw ClamAV port 3310. The local worker is manual and not always-on.

The Compose stack is an operational deployment template, not proof that ClamAV or S3 works in the live project. Provider-backed upload/download, scanner reachability, scheduled execution, and deletion/retention behavior must be exercised in the final end-to-end acceptance test.



## Organization invitations

Owners and administrators can create seven-day, role-scoped invitations for an email address, list invitation metadata, revoke an unused invitation, and accept an invitation while signed in to the matching account. The database stores only a SHA-256 token hash; the raw random token is returned once with no-store caching and must be shared through an approved private channel. Acceptance checks expiry, revocation, single use, matching account email, active organization status and existing membership state inside a serialized transaction. A suspended membership cannot be silently reactivated by an invitation; a previously revoked membership can be reinstated only through a fresh owner/admin invitation. Pending invitations are automatically revoked when the target member is removed or the organization is suspended/quarantined, so a stale token cannot become valid after later reactivation. Administrators cannot invite other administrators. Invitation email delivery is not included and must be supplied through an approved provider/workflow before this can be treated as a turnkey invitation system.

## Organization membership recovery

Organization owners and authorized administrators can reinstate a membership previously marked `REVOKED` by adding the account again. Reinstatement updates the existing membership row rather than creating a duplicate, records a distinct audit event, and applies the requested role under the same organization-first lock. An administrator cannot reinstate an administrator membership; that remains an owner-only action. Memberships in `SUSPENDED` or other non-revoked states are not silently reactivated by this path, preserving organization-level and independent suspension decisions.


### Dispatch retry recovery

Administrators can retry a previously CANCELLED or REJECTED dispatch offer through `POST /api/network/dispatch-requests/{request_id}/retry`. The endpoint locks the incident, organization and dispatch in the established order, requires an active incident and active verified organization, refuses to retry while a previous unit reference remains, and clears only terminal response/assignment fields. A PENDING retry is idempotent; every actual retry is audited. The original `created_at` and `requested_by` history is preserved. This does not automatically assign a unit or send an external agency dispatch.


### Dispatch live synchronization

The desktop Network portal listens to an organization-scoped SSE dispatch stream and refreshes the authoritative dispatch list when a dispatch lifecycle hint arrives. It also refreshes every 15 seconds to recover missed Pub/Sub notifications or Redis outages. Events are published after committed database writes and contain identifiers/status only, never incident narrative or private user data. Mobile UI behavior is unchanged.


### Android confirmed-dispatch inbox

The bearer-authenticated unit feed `GET /api/network/devices/{device_id}/dispatches?after_id={dispatch_id}` now includes the incident narrative and available coordinates alongside confirmed assignment metadata. It remains scoped to the active enrolled unit and active organization, returns only CONFIRMED assignments for non-resolved incidents, and is bounded to 20 records per response.

The Android client persists new confirmed assignments into a bounded encrypted in-app inbox before advancing its monotonic cursor. Notifications and the inbox are informational delivery of a decision already made by an authorized human dispatcher. The endpoint cannot accept, reject, confirm or reassign offers.

Organization-level PENDING offers are intentionally not actionable with a unit bearer token: offer decisions require a human OWNER, ADMIN or DISPATCHER membership. Mobile offer acceptance/rejection is pending a secure human mobile authentication/session and API authorization design; no device-credential bypass is permitted.


The same device feed now also returns a bounded page of PENDING dispatch offers scoped to the enrolled device's active organization, using an independent `after_offer_id` cursor. The Android client stores these offers separately in encrypted state and displays them as incoming organization offers. The response explicitly states that a human organization membership decision is required. This read-only device feed does not add a device-token accept/reject capability; organization decisions remain protected by OWNER/ADMIN/DISPATCHER membership authorization.


For reconciliation, the device feed includes `offer_statuses`, a bounded latest-100 status snapshot with offer status, response metadata, confirmation time and assigned unit. The Android client updates matching locally cached offer records from this snapshot, including after a human dispatcher accepts, rejects, confirms or retries an offer. The snapshot does not grant decision authority to the device.
