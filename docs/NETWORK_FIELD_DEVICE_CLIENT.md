# National Emergency Network field-device client contract

Status: Android starter implementation exists under `field-device/android/`; this contract remains the security and acceptance specification. The app has not yet been SDK-built or hardware-tested and is not approved for operational deployment.

## Client responsibilities

A field client must be designed for intermittent connectivity and must never treat a locally queued location as a server-confirmed update.

- Enroll a device while an authorized organization operator is signed in. Display the one-time bearer token once and store it only in platform secure storage (Android Keystore-backed storage or iOS Keychain). Never store it in browser localStorage, logs, analytics, crash reports or ordinary preferences.
- Keep the token scoped to one unit. Provide an operator-visible revoke/sign-out action and clear local credentials on logout, device reassignment or suspected compromise.
- Request location only with explicit operator and platform permission. Show the last capture time and whether the location has actually been acknowledged by the server.
- Persist the next sequence number and queued points atomically in encrypted application storage. A sequence number must never be reused for a different payload.
- Encrypt queued coordinates and metadata at rest with a per-installation data key protected by platform secure storage. Exclude queue contents from cloud backups where the platform permits.
- Bound queue size and retention. When the queue is full, surface the condition to the operator; never silently discard unacknowledged emergency telemetry.
- Use exponential retry with jitter, network-aware backoff and a cap. Do not spin continuously while offline.
- On reconnect and periodically while online, call the authenticated heartbeat endpoint. It confirms that the credential and organization are still active, refreshes device last-seen time, and returns the authoritative sequence watermark, unit availability, batch endpoint and maximum batch size. Reconcile the watermark and availability, then replay strictly increasing batches of at most 100 points.
- Remove local points only after a successful acknowledgement. On timeout, retry the exact same sequence and payload; the API's retained receipt makes exact retries idempotent.
- Treat HTTP 409 as a sequence/payload conflict requiring operator-visible reconciliation. Do not skip forward or rewrite a previously transmitted sequence automatically.
- Treat 401 as invalid/revoked credentials and 403 as an inactive/suspended organization or unit access denial. Stop telemetry and require an authorized operator to resolve it.
- Respect the API's two-minute live-location freshness window. A successful historical replay does not necessarily mean that the live marker was updated; use the response's current-location flag and show stale status clearly.

## Server API sequence

1. Enroll with `POST /api/network/units/<unit_id>/devices`; capture the returned token once.
2. Reconcile with `POST /api/network/devices/<device_id>/heartbeat` using the bearer token. The response includes `last_sequence`, `unit_availability`, `server_time`, `sync_endpoint` and `max_batch_size`; it is marked `Cache-Control: no-store, private`. The read-only `GET /status` endpoint remains available for diagnostics. Revocation serializes on PostgreSQL using the shared organization → unit → device lock order, matching availability and dispatch confirmation; this prevents lock-order cycles with in-flight telemetry, heartbeat, rename and credential rotation. Repeated revocation is idempotent. On PostgreSQL, heartbeat acquires organization, unit and device locks in that order while checking state and recording last-seen time, so revocation or organization suspension serializes with the heartbeat.
3. Poll `GET /api/network/devices/<device_id>/dispatches?after_id=<cursor>` with the same bearer credential to receive only unit assignments already confirmed by an authorized human dispatcher. Persist the monotonic `next_after_id` only after notifications are successfully surfaced; this is periodic polling, not push delivery, and the device cannot accept or reject dispatch offers.
4. Send one point with `POST /api/network/devices/<device_id>/location` or a strictly increasing batch with `POST /api/network/devices/<device_id>/locations/batch`.
5. Persist the acknowledgement and delete only acknowledged queue entries.
6. Reconcile again after long offline periods, app restoration or a sequence conflict. Treat heartbeat 401/403 responses as hard stops; do not continue queue replay.
7. Rotate a credential with `POST /api/network/devices/<device_id>/rotate-token` from an authorized owner/admin/dispatcher session if the token may be exposed. The replacement is returned once, the old token stops authenticating immediately, and the sequence watermark is preserved so an existing encrypted queue can continue reconciliation with the new token. Revoke with `DELETE /api/network/devices/<device_id>` when the device is lost, retired or must be disabled; authorized OWNER/ADMIN/DISPATCHER members can still revoke credentials while their organization is suspended, so suspension does not strand active device tokens. Revoked credentials cannot be rotated and require a fresh enrollment.

The current Android starter implements encrypted token/queue storage, explicit foreground GPS sharing, bounded queueing, WorkManager retry, heartbeat reconciliation and sequence-acknowledgement handling. It does not yet implement QR enrollment or hardware-backed device attestation. The client must not infer authorization from an organization or unit identifier supplied in a local configuration file. The server remains authoritative.

## Security and acceptance tests

Before field use, test at minimum:

- Token storage is protected by platform secure storage and is absent from logs, backups and exported diagnostics.
- App process termination during queue writes cannot corrupt or reuse sequence numbers.
- Network loss before request, during upload and after server commit but before response.
- Exact retries, mixed old/new batches, conflicting sequence reuse and expired receipt windows.
- Device revocation, organization suspension, member removal and unit reassignment while the app is offline.
- Clock skew, stale capture timestamps, denied location permission, low battery and storage exhaustion.
- Queue encryption, key invalidation, device lock state and secure deletion on logout/revocation.
- No duplicate or backwards movement of the server's current live location after replay.

Do not claim end-to-end encryption for location telemetry unless transport, device storage, server processing and key management have been independently reviewed. HTTPS protects data in transit; the current API necessarily processes coordinates on the server.

## Native human dispatcher session API

The Android field-device client can establish a separate human session through the existing Flask signed-session mechanism:

- `POST /api/network/mobile/session` accepts an email/password JSON body and returns either a signed session cookie plus CSRF token, or a short-lived MFA-pending cookie when the account has TOTP enabled. The response is `no-store`.
- `GET /api/network/mobile/session` reports the current signed-in human identity.
- `POST /api/network/mobile/session/logout` clears the signed session.
- Store the session cookie and CSRF token only in the Android Keystore-protected encrypted state. Send the cookie on human API calls and `X-CSRFToken` on POST decisions. Never send the human cookie as a device bearer credential or vice versa.
- Accounts with TOTP enabled receive a separate five-minute mobile MFA challenge after password verification. The Android client submits either a six-digit authenticator code or a one-time recovery code to POST /api/network/mobile/session/mfa. TOTP verification enforces a monotonic last-used counter, and recovery-code verification consumes the matching hashed code atomically. Administrator accounts without an enrolled factor are directed to the established web MFA enrollment flow when administrator MFA is required; password-only administrator sessions are never issued.
- Dispatch decisions still pass through the existing `OWNER`/`ADMIN`/`DISPATCHER` membership check, active-organization check, incident lifecycle check and audit path. A driver/viewer membership or device bearer token cannot accept or reject an offer.
- Session expiry or CSRF rejection requires the human operator to sign in again. The device GPS credential and telemetry queue are independent and remain usable without a human session.

This API is implemented in source and wired to the existing password verifier, TOTP/recovery-code verifiers and CSRF service. Android sign-in and MFA UI integration is present; SDK/device acceptance and runtime verification remain pending.

### Android implementation status

The Android starter now includes a separate human dispatcher sign-in form, supports TOTP and one-time recovery-code challenges, stores active and pending signed session cookies plus the CSRF token only inside the existing Android Keystore-backed encrypted state, and exposes an organization-offer workflow. It loads only ACTIVE organizations with ACTIVE OWNER/ADMIN/DISPATCHER membership, lists pending offers, and submits ACCEPT/REJECT decisions using the human session cookie plus CSRF header. The existing device bearer token remains isolated for telemetry and inbox polling. The sign-out action clears the human session state separately; the full credential-erasure action clears both human and device state.

This is source implementation only. Android SDK compilation, session expiry/CSRF behavior, server integration and physical-device acceptance have not been run.

### Android responder availability controls

The native app now lists response units only from organizations where the signed-in human has an ACTIVE membership and an operational role (OWNER, ADMIN, DISPATCHER or DRIVER). It submits availability changes through the existing human-session and CSRF-protected unit endpoint. Drivers can select AVAILABLE or OFFLINE; only OWNER/ADMIN/DISPATCHER can select MAINTENANCE. The server remains authoritative: BUSY units cannot be manually released, and AVAILABLE is rejected unless the unit has a fresh GPS fix within the existing two-minute window.

Human mobile sessions have a server-enforced one-hour lifetime aligned with the default CSRF token time limit. Expired mobile sessions are rejected by the Network blueprint and require a fresh password sign-in; the longer-lived Flask cookie by itself does not extend this authorization window.

The Android encrypted-state validator now checks the human session cookie, CSRF token and account metadata for type/length/line-break consistency before those values can be used. Incomplete or malformed human-session state is rejected and requires sign-in again.

### Offline human dispatch decision retry

Android now writes each ACCEPT/REJECT choice and its exact response note to a bounded encrypted queue before sending it. A network failure or expired session leaves the exact decision queued. After reconnecting and signing in again, the operator can manually retry the queue; the server's existing exact-decision idempotency returns the original result for an identical decision/note. Conflicting decisions and server-side 409 responses remain queued for operator reconciliation rather than being silently rewritten or discarded. The queue is capped at 50 and is removed only after a successful server acknowledgement or explicit full local credential erasure.

Each queued human decision is bound to the numeric user ID of the human who made it. A different account cannot retry or overwrite that queued decision; the original responder must sign in again. This prevents a second local account from accidentally submitting another user's offline decision.
Queued decisions are bound to the original human account, including their exact response note. Notes may contain normal multiline text but remain bounded to 1,000 characters.
