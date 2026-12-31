# National Emergency Network real-time architecture

Status: Redis-backed SSE and an initial WebSocket gateway are implemented as optional self-hosted transports. The primary Vercel Hobby + Supabase Free profile does not provision Redis or the gateway and relies on authorized REST polling. Supabase Realtime Broadcast is a future alternative pending a secure custom-session JWT/RLS bridge. Voice calling is not implemented.

## Decision boundary

The current deployment target is Vercel Hobby + the existing Supabase project, with no additional purchases. For that profile, keep Flask REST APIs and PostgreSQL as the source of truth; leave Redis and the separate gateway disabled; and keep bounded REST polling active. Supabase Realtime Broadcast can replace some polling later, but private channels require a verified JWT bridge from Flask custom session auth and RLS policies mapping application users and organization memberships. This integration is not implemented; do not use public topics for organization/incident events. The earlier persistent gateway + Redis topology below remains an optional self-hosted architecture, not the primary free-tier deployment plan.

The recommended topology is therefore:

- Keep the existing Flask application and REST APIs as the source of truth.
- Host a separate persistent real-time gateway on a long-running service (the existing Render service family is the first deployment candidate).
- Use the already provisioned shared Redis service for cross-worker event fan-out and short-lived presence metadata. Do not use process-local dictionaries as shared state.
- Keep REST polling available as a fallback; the current SSE stream carries message-created notifications only, and the browser re-fetches authoritative message content through REST.
- Keep voice/group calling as a separate media subsystem. Do not tunnel audio through the application event gateway.

This is a deployment direction, not permission to deploy or provision paid infrastructure.

## Event gateway contract

The implemented gateway authenticates using a short-lived, single-purpose HMAC ticket minted by Flask. The ticket is sent in the first WebSocket frame, is consumed once through Redis and is never accepted from a URL query parameter. It must not accept a user ID, organization ID or role supplied by the browser as proof of identity.

After authentication, the server derives the user's active organization memberships and incident access from the database. Every subscription and every event delivery must be scoped to those permissions. A room name supplied by a client is never sufficient authorization.

Current WebSocket/SSE event allowlist is conversation-message notification IDs only. The following event types are future candidates and are not currently broadcast:

| Event | Authorized recipients | Payload |
|---|---|---|
| `network.message.created` | Active participants in that incident conversation | Message ID, conversation ID, sender display name, text, creation time |
| `network.message.read` | Authorized participants in that conversation | Conversation ID, user display name, last-read message ID |
| `network.dispatch.updated` | Authorized members of the target organization and administrators | Dispatch ID, incident ID, status, response metadata |
| `network.unit.location.updated` | Administrators and authorized members of that unit's organization | Unit ID, coordinates, accuracy, recorded time, freshness |
| `network.unit.availability.updated` | Administrators and authorized members of that unit's organization | Unit ID, availability, updated time |

Do not broadcast evidence contents, bearer tokens, credential hashes, private contact details, full user records, or unrestricted incident reports. Event payloads should be minimal and clients should re-fetch authoritative state through the existing access-controlled REST endpoint.

## Delivery and reliability

- Treat PostgreSQL/SQLite records as authoritative; Redis is transport/presence infrastructure, not the durable message store.
- Publish events only after the database transaction commits. A rolled-back write must never generate a success event.
- Include a stable event ID and entity version/cursor so clients can deduplicate and recover missed updates.
- Reconnect with bounded exponential backoff and jitter. After reconnect, clients re-fetch messages using `after_id`, refresh dispatch state and reload currently authorized live units.
- Use server-side heartbeat and idle timeouts. Expire presence rather than assuming a disconnected client is still online.
- Enforce per-user connection limits, message size limits, origin validation, rate limits and audit logging.
- Do not promise exactly-once delivery. Design for at-least-once delivery with client-side deduplication.
- If Redis or the gateway is unavailable, the REST polling path remains usable and the UI must show that live updates are degraded.

## Voice and group calling

Voice needs a dedicated WebRTC media/signalling provider or a self-hosted SFU. Before implementation, select the provider and confirm its data residency, retention, encryption, recording defaults, emergency-service suitability, pricing, regional availability and operational support.

The application should issue short-lived room grants only after checking incident participation and organization status. Grants must be scoped to one room and one role, expire quickly, and be revocable. Never put provider API secrets in browser code. Recording must be disabled by default unless a documented legal and operational policy explicitly authorizes it.

No provider is selected by this ADR, so voice calling remains unimplemented. The current SSE implementation is not a substitute for voice signalling or media transport.

## Deployment and operations gates

Before enabling the gateway:

1. Confirm the persistent hosting region and service owner.
2. Confirm Redis TLS, private networking, credentials, eviction policy and outage behavior.
3. Add gateway health/readiness endpoints and connection/queue metrics without logging message bodies or tokens.
4. Configure trusted origins, HTTPS/WSS, session-cookie policy and secret rotation.
5. Test revoked users, suspended organizations, removed memberships, incident closure, reconnect, duplicate events, Redis outage and cross-organization isolation.
6. Run load tests for expected concurrent connections and reconnect storms.
7. Keep the gateway feature flag off until security and operational acceptance is complete.

A green application test suite alone does not satisfy these gates. Do not use this feature for real emergency operations until agency authorization, security review and operational acceptance are complete.

## Implemented gateway foundation

The branch now includes an initial persistent WebSocket gateway in `realtime_gateway.py`, with a non-root container definition under `deploy/realtime-gateway/`.

- Flask mints a 60-second HMAC-SHA256 connection ticket at `POST /api/network/realtime-ticket`. The request must contain 1–10 unique conversation IDs and the signed-in user must have access to every requested conversation.
- The gateway verifies the signature, expiry, exact claim schema, positive user ID and conversation scope before subscribing to Redis channels. Browser-supplied room names are never accepted as authorization. While connected, the browser requests a fresh ticket from Flask every 20 seconds; Flask rechecks the user's current conversation membership and organization status. The gateway accepts only a one-time signed renewal for the same user and exact conversation set, consumes its JTI through Redis, and closes the socket on invalid, replayed, expired or scope-changing renewals. This bounds stale WebSocket authorization to the renewal interval plus request/transport latency without trusting client-supplied organization or room claims.
- The browser sends the short-lived ticket in the first WebSocket authentication frame, not in the URL, so reverse-proxy access logs do not capture the bearer ticket. The gateway enforces a strict HTTPS origin allowlist, consumes each ticket once through Redis, and limits each user to five concurrent sockets using unique expiring Redis sorted-set leases. Rejected quota claims are removed atomically. It sends notification IDs only, rejects client command frames other than the signed same-scope renewal frame, and closes the socket when the latest short-lived ticket expires. Clients must obtain a fresh ticket to reconnect and re-check access.
- `GET /health/live` and `GET /health/ready` provide process and dependency readiness checks.
- The Compose runtime is read-only, drops Linux capabilities, disables privilege escalation, bounds process/memory/CPU use and rotates container logs. The repository-level `.dockerignore` excludes environment files, local databases, developer state and tests from Docker build contexts.

Required gateway environment:
- `RESCUEIQ_REALTIME_TICKET_SECRET`: same random secret (at least 32 characters) in Flask and gateway; keep server-only.
- `RESCUEIQ_REALTIME_REDIS_URL`: shared Redis connection URL, preferably TLS.
- `RESCUEIQ_REALTIME_ALLOWED_ORIGINS`: comma-separated exact HTTPS origins, without paths.

The gateway is an initial runtime foundation, not a completed production service. Browser client integration is present in the Network portal with SSE fallback. It still needs deployment to a persistent host, load/abuse testing, metrics and operational review. Do not expose the gateway until its secret, Redis access and exact trusted origins are configured.


## Organization dispatch event stream

Organization members can subscribe to the authenticated `GET /api/network/organizations/{organization_id}/dispatch-events` SSE endpoint. The server checks active membership before subscribing and rechecks it every 15 seconds. Redis events contain only an event ID, organization ID, dispatch ID, status and update time; the browser re-fetches the authoritative dispatch list through the access-controlled REST endpoint. Dispatch offer creation, accept/reject, human confirmation, reassignment, cancellation and retry publish only after their database transaction commits. Failed or missed Pub/Sub hints are recovered by the desktop portal's 15-second REST refresh; mobile UI behavior is unchanged. Organization suspension/revocation terminates the stream on its next authorization check.


## Incident synchronization

The administrator incident map/dashboard retains its existing five-second REST refresh against the authenticated `/api/incidents` endpoint. This is the authoritative incident-state path and recovers changes independently of conversation/dispatch Pub/Sub. No separate incident SSE channel was added because the current dashboard already performs bounded periodic refresh and the source review found no separate incident notification contract to preserve. Browser execution and end-to-end latency were not verified.
