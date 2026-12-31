# RescueIQ Autonomous Development Progress

Repository: `talhaali404/RescueIQ`
Working branch: `feature/national-emergency-network`
Pull request: #53 (keep open and draft; do not merge or deploy)

## Execution constraints
- Preserve existing working functionality; prefer additive, narrowly scoped changes.
- Do not run tests, builds, lint, QA, security scans, manual UI checks, or deployment verification. The only permitted validation exception is Jinja syntax and delimiter-collision validation when an essential template change is made.
- Do not merge or deploy.
- Keep development changes desktop-only unless mobile work is explicitly requested.
- Avoid template changes unless essential; if a template change is necessary, run only Jinja syntax and delimiter-collision validation before pushing it. Do not run the broader test/QA suite.
- Provider credentials, external agency agreements, production infrastructure, and physical-device acceptance cannot be completed from source-code changes alone.

## Development roadmap

### A. Core platform and compatibility
- [x] Preserve the existing Flask application and add the National Emergency Network as an additive feature.
- [x] Add organization, membership, unit, dispatch, telemetry, conversation, evidence, device, and read-receipt persistence.
- [x] Support SQLite and PostgreSQL paths with additive initialization/migration behavior.
- [x] Add supporting indexes for organization/status, availability, telemetry, dispatch, evidence, and conversation queries.
- [x] Add bounded identifier parsing and database/API input limits.

### B. Organization onboarding and governance
- [x] Organization registration and pending review lifecycle.
- [x] Private evidence upload, metadata, review, download authorization, malware scan and quarantine lifecycle.
- [x] Organization suspension/reactivation and membership suspension restoration safeguards.
- [x] Owner/admin role enforcement and membership recovery/revocation.
- [x] Review organization evidence-quarantine lifecycle; quarantine now marks only previously active memberships for restoration, and clean reactivation restores those memberships without reviving independently suspended accounts.

### C. Field units and device telemetry
- [x] Unit registration, member management, availability controls, and fresh-location rules.
- [x] Device enrollment, one-time bearer credentials, rotation, revocation, and status reconciliation.
- [x] Bounded telemetry batches, sequence ordering, idempotent receipts, and offline replay contract.

### D. Dispatch, routing, and communication
- [x] Organization dispatch offers and decisions.
- [x] Human administrator confirmation, cancellation, unit assignment, and reassignment safeguards.
- [x] Synchronize Network dispatch offers and assigned-unit availability when the core incident workflow resolves an incident.
- [x] Incident-scoped conversations, bounded message reads, and monotonic read receipts.
- [x] GraphHopper road-distance/duration estimate integration with bounded provider responses.
- [x] Redis-backed SSE and optional short-lived-ticket WebSocket gateway with authorization checks and fallback.
- [x] Review messaging/realtime failure paths: SSE frames now use real protocol delimiters, and Redis publisher clients close even when publish raises.
- [blocked] Automatic agency-system dispatch, validated traffic-aware emergency ETAs, road closures, and emergency-vehicle routing require external provider/agency integrations and validation.
- [blocked] Voice calling and mobile push are not implemented; no provider or product requirements have been approved.

### E. Evidence and background processing
- [x] Bounded scheduled evidence rescan worker and scan-claim lease recovery.
- [x] ClamAV worker container and private-network deployment template.
- [x] Worker retry behavior, graceful shutdown, and failed-scan fail-closed behavior.
- [x] Review worker configuration and stale-claim handling; allow the documented zero-day stale-scan disable setting and fall back safely for invalid log-level configuration.
- [x] Close per-record object-storage clients after scheduled evidence scans and stream backup checksum verification in bounded chunks; reject symlinked backup entries.
- [x] Correct PostgreSQL backup TLS option handling so pg_dump receives certificate settings through supported libpq environment variables rather than unsupported command-line switches.
- [x] Harden backup-manifest verification against malformed entries, duplicate filenames, symlinked manifests, invalid digests and file-size mismatches.
- [x] Reconcile the production runbook with the actual Render blueprint and dedicated evidence-worker/realtime-gateway container assets, while documenting which production services remain unprovisioned.
- [blocked] Scheduler provisioning, ClamAV signature operations, private scanner connectivity, and provider-backed end-to-end acceptance require operator infrastructure and credentials.

### F. Realtime gateway and deployment configuration
- [x] WebSocket gateway, single-use tickets, exact HTTPS origin allowlist, and connection leases.
- [x] Redis readiness/error handling and bounded gateway behavior.
- [x] Container deployment templates and Render environment declarations.
- [x] Readiness preflight script for provider configuration.
- [x] Review deployment configuration and operational documentation consistency; documented worker controls and corrected operational runbook details.
- [blocked] Production gateway host, shared Redis, private object storage, scanner network path, secrets, trusted origins and monitoring require operator provisioning. Independent automated backup/DR is deferred and is not a Phase 1 blocker.

### G. Frontend and user workflows
- [x] Existing network portal and organization/unit/dispatch/evidence/conversation workflows are included in the branch.
- [x] Browser authorization and CSRF-protected mutations use existing application protections.
- [x] Review the Network portal's desktop workflows and API integration; existing workflows cover onboarding, evidence, membership, units, device credentials, dispatch and conversations.
- [x] Add retry-safe idempotency keys to desktop conversation message submission; Jinja delimiters and the unchanged Jinja token sequence were checked before pushing.
- [blocked] Browser UI execution, screenshot QA, and end-to-end checks are prohibited by the current no-check instruction.

### H. Documentation and delivery
- [x] National Emergency Network architecture and API documentation.
- [x] Field-device and realtime architecture documentation.
- [x] Evidence-worker operational documentation.
- [x] Keep this progress file updated at each meaningful milestone.
- [blocked] Automated checks, tests, builds, lint, security scans, QA, merge, and deployment are explicitly prohibited.

## Previously completed development milestones
- Evidence download verifies stored content length, metadata SHA-256, actual byte count, and actual SHA-256.
- Identifier and numeric parsing is bounded to prevent oversized values.
- GraphHopper requests reject redirects, request identity encoding, enforce JSON content type, and cap response bodies.
- Dispatch decisions re-check incident state in the conditional update.
- WebSocket origins and gateway URLs use canonical HTTPS/WSS validation.
- Dispatch admin status queue has a supporting status/id index.
- Readiness and WebSocket Redis initialization failures are handled without leaking an uninitialized client.
- Regression coverage was added for the above cases; tests have not been executed under the current instruction.

## Current active task
Final source-level reconciliation of organization, dispatch and conversation workflows is complete. The review covered membership and organization lock ordering, multi-tenant access, dispatch state transitions and idempotency, read receipts, message deduplication, API pagination/identifier precision, telemetry quotas, realtime leases and resource bounds. Desktop-only Network controls use exact string IDs; mobile layouts and mobile-visible workflows remain unchanged. No tests, builds, lint, QA, security scans, or manual UI checks were run.

## Remaining implementation tasks
1. [x] Finish the organization/dispatch/conversation source-level review, including transaction boundaries, idempotency and remaining multi-tenant edge cases.
2. [x] Finish source-level realtime gateway lifecycle review: single-use tickets, origin checks, renewable authorization, connection leases, Redis failure handling, resource cleanup, bounded frames, keepalive and readiness.
3. [x] Wire dispatch reassignment and terminal-offer retry into the administrator workflow/API; add organization-scoped dispatch SSE with desktop-only subscription and REST recovery.
4. [x] Add expiring, one-time, revocable organization invitations with account-email matching, role limits, suspension/member-removal invalidation, audit history and transaction rollback protection.
5. [x] Close evidence content-integrity gaps with strict PDF/image structure validation, ClamAV signature freshness enforcement, persistent quarantine on download-integrity mismatch, worker/admin quarantine parity and scanner monitoring.
6. [x] Review API/session protections, worker recovery, database/Redis integration, monitoring and operational templates; retain explicit external acceptance blockers.
7. [x] Validate the unchanged Jinja token structure and absence of delimiter collisions for the desktop dispatch stream addition; no broader checks were run.
8. [x] Update this file after each milestone and record the latest implementation commit.

## Blocked / external acceptance tasks
- Approved authenticated cloud-scanner provisioning, private scanner connectivity and real infected/clean/corrupt file acceptance. Local ClamAV is development-only and not a production dependency.
- Private evidence bucket ACL/policy validation, encryption-at-rest verification and provider-backed upload/download acceptance.
- Persistent Redis and WebSocket gateway hosting, network ACLs, TLS/origin/secrets and live concurrency/recovery acceptance.
- ~~Off-site backup replication and an actual isolated database restoration drill.~~ Removed from Phase 1 scope; deferred to a separately approved future phase.
- Separate external monitoring host installation and real alert-delivery verification.
- Production security acceptance, performance/capacity validation, browser end-to-end acceptance, tests/builds/QA (not run under the current instruction) and production deployment.
- Cloud malware scanner provisioning and provider-backed evidence acceptance remain blocked; production evidence uploads fail closed until an approved scanner is available.
- Real agency agreements/integrations, mobile push and voice calling remain outside current source scope.

## Latest implementation checkpoint
The current branch HEAD is authoritative; consult the latest PR #53 metadata for its exact commit SHA. Progress is maintained on `feature/national-emergency-network`.

## Final source-level status
- Organization onboarding, governance, evidence review/quarantine, membership restoration, unit/device management, telemetry, dispatch, conversations, SSE, WebSocket gateway, worker scripts, deployment templates, desktop Network portal and documentation are implemented in this branch.
- Additional source-level fixes in this execution addressed worker configuration, expired realtime leases, valid SSE framing, Redis publisher cleanup, evidence-quarantine membership restoration and exact telemetry payload fingerprints.
- No additional feature was invented where external provider/product decisions are absent.

## Current session notes
Worker configuration now matches the documented CLI behavior: zero disables stale CLEAN rescans, and an invalid log-level environment value falls back to INFO. Regression coverage was added but not executed.

Realtime lease refresh now requires the existing lease score to remain strictly in the future; expired leases are removed and the connection must close instead of reviving an expired slot. Regression coverage was added but not executed.

Organization/dispatch/conversation review identified malformed SSE framing caused by double-escaped line delimiters; a shared frame serializer now emits proper SSE frames, with regression coverage added but not executed. Redis Pub/Sub publisher cleanup is now guaranteed with a finally block after publish attempts.

The `.env.example` now documents the evidence worker's interval, batch limit, stale-scan age (including the zero-day disable option), and log-level settings. The Network portal's desktop-only changes preserve the exact Jinja statement/expression sequence; the Jinja syntax skeleton was parsed and no delimiter collisions were introduced. Mobile layouts and mobile-visible workflows remain unchanged.

Evidence quarantine now sets the membership restoration marker in both manual-rescan and scheduled-worker paths. Regression coverage now checks that clean reactivation restores those previously active members while preserving the marker reset; tests were added but not executed.

Telemetry idempotency fingerprints now use the exact binary float values and capture-time string instead of rounded decimal formatting, preventing distinct high-precision coordinates/accuracy values from colliding as an identical retry. Regression cases were added for both single-point and batch APIs; tests were not executed.

Deployment configuration and operational documentation were reviewed. The sample environment file now exposes all evidence-worker controls, and field-device documentation accurately describes restart behavior without changing mobile source code.

No tests, builds, lint, QA, security scans, or manual checks have been run.
No merge or deployment has been performed.

Production-hardening continuation: backup verification now hashes files incrementally in 1 MiB chunks rather than loading complete database archives into memory, and rejects symlinked manifest entries. The scheduled evidence rescan worker now closes each per-record S3-compatible storage client in a finally block after the object body is consumed. Changes were committed without running tests, builds, lint, QA, security scans, or manual checks.

PostgreSQL backup hardening: TLS certificate and key settings parsed from the database URL are now passed only through the supported PGSSLROOTCERT/PGSSLCERT/PGSSLKEY environment variables. The previous code also emitted unsupported pg_dump command-line switches, which could make certificate-configured backups fail before connecting. No commands or validation checks were run.

Operational documentation reconciliation: the production runbook now accurately describes the Render web/Redis blueprint and the separate evidence-worker and realtime-gateway Docker Compose assets. It distinguishes those existing templates from infrastructure that remains unprovisioned, including the main app container, reverse proxy, private evidence services, gateway hosting, and scheduler. No deployment or validation commands were run.

Backup recovery hardening: verification now validates manifest version and structure, rejects symlinked manifests and duplicate/unsafe filenames, validates SHA-256 formatting, and compares recorded sizes before hashing. Checksums remain streamed in bounded chunks. No tests or operational restore drills were run.

SQLite backup portability: backup creation, backup verification, and isolated restore now construct read-only SQLite URIs with pathlib's URI-escaping `as_uri()` rather than interpolating filesystem paths. This handles spaces and reserved path characters consistently across Windows and POSIX paths. No commands or validation checks were run.


Manifest resource-boundary hardening: backup verification now caps manifest reads at 1 MiB, rejects more than 16 database entries, requires an integer format version (not a boolean), and permits only short portable ASCII filenames that cannot contain path separators or alternate data-stream syntax. Backend identifiers are validated before archive processing. No tests, builds, lint, QA, security scans, or manual checks were run.


Restore manifest consistency hardening: the isolated SQLite restore now requires every restore entry to be a unique SQLite filename from the just-verified backup set, and rejects changed, duplicated, missing or unverified entries before staging any file. This prevents a second manifest read from introducing a new filesystem path after verification. No tests or restore drills were run.


Escalation worker lifecycle hardening: importing the Flask application from the standalone `worker.py` previously could also start the production WSGI module's embedded daemon escalation thread, causing two escalation loops in the dedicated worker process. The standalone worker now sets an explicit suppression flag before importing the app, and app startup honors that flag while preserving the WSGI embedded-worker path. No tests, builds, lint, QA, security scans, or manual checks were run.


API payload validation hardening: mutating Network endpoints now enforce text types for organization review notes, member email/roles, unit and device names, registration codes, dispatch messages/decisions/notes, and conversation messages. Overlong notes/messages/codes are rejected instead of silently truncated. This prevents malformed JSON objects, arrays, numbers, booleans and nulls from being coerced into operator-facing text. No tests, builds, lint, QA, security scans, or manual checks were run.


Concurrent lifecycle hardening: dispatch-offer creation now locks the incident against closure and locks eligible organizations in stable ID order before inserting offers, preventing stale active-state decisions and reducing multi-organization lock-order deadlocks. Conversation creation now locks the incident and active organization before insertion on PostgreSQL. No tests, builds, lint, QA, security scans, or manual checks were run.


Database error semantics: organization member invitation and response-unit creation now map actual integrity/constraint conflicts to HTTP 409, while unexpected database or audit failures are logged and return HTTP 500. Previously, all exceptions in these workflows were incorrectly presented as duplicate conflicts. No tests, builds, lint, QA, security scans, or manual checks were run.


API response-bound hardening: evidence, organization, membership, response-unit, device, live-unit and available-unit collection endpoints now enforce a maximum page size of 500, validate limit/offset query values, use deterministic ordering and return has_more/next_offset metadata while preserving the existing collection keys. No templates were changed; the desktop portal continues using the default first page. No tests, builds, lint, QA, security scans, or manual checks were run.


API documentation update: documented the collection pagination contract (including page-size and offset bounds), continuation metadata, strict text payload validation, and transaction locking for dispatch-offer and conversation creation. No tests, builds, lint, QA, security scans, or manual checks were run.


Additional API schema hardening: organization registration now requires all textual profile fields to be JSON strings and rejects overlong registration number, service area and phone values instead of silently truncating them. Evidence review notes/decisions and unit availability enum values are type-checked before persistence. No tests, builds, lint, QA, security scans, or manual checks were run.


Multi-tenant permission correction: the device-revocation exception for a suspended organization now requires the membership restoration marker that proves the operator was active when the organization was suspended. Independently suspended members (including those in an otherwise active organization) no longer inherit this emergency revocation privilege. The organization → unit → device lock order remains unchanged. No tests, builds, lint, QA, security scans, or manual checks were run.


Dispatch authorization race hardening: ACCEPT/REJECT decisions now acquire the organization-first lock and re-evaluate active membership/role before changing offer state. This serializes decisions with organization suspension and membership revocation instead of relying on a pre-lock authorization read. Incident activity remains rechecked in the conditional update. The API guide now documents the narrowed suspension exception for device revocation and the dispatch authorization lock. No tests, builds, lint, QA, security scans, or manual checks were run.


Permission documentation update: clarified that device revocation during organization suspension is limited to operators whose active memberships were suspended as part of that same organization suspension; independently suspended members are excluded. Documented the organization-first authorization lock for dispatch decisions. No checks were run.


Final payload-coercion sweep: the remaining organization member-role update and dispatch-cancellation note fields now require JSON strings and enforce the 1,000-character note bound. This closes the remaining arbitrary-object-to-text coercion paths found in the Network API module. No tests, builds, lint, QA, security scans, or manual checks were run.


Collection pagination completion: admin organization review, organization/admin dispatch queues, and organization/admin conversation lists now support bounded limit/offset pagination with stable ordering and continuation metadata. The API guide records endpoint-specific defaults and the common 500-row ceiling. Existing response array names remain unchanged. No checks were run.


Dispatch lifecycle integration: the existing administrator incident-update workflow now cancels pending, accepted and confirmed Network dispatch offers when an incident is resolved, in the same database transaction as the incident status change. Any assigned BUSY unit is moved to OFFLINE rather than automatically marked available, and each cancellation is audited. The National Emergency Network guide documents this behavior. No tests, builds, lint, QA, security scans, or manual checks were run.


Dispatch reassignment implementation: added an administrator-only endpoint for reassigning a confirmed offer to another fresh AVAILABLE unit belonging to the same organization. The transaction locks the offer, incident, organization and both unit rows in stable order, claims the replacement, updates the confirmed assignment, releases the prior BUSY unit to OFFLINE, and records an audit event. Integrity conflicts return 409. The API guide documents the workflow. No tests, builds, lint, QA, security scans, or manual checks were run.


Idempotent create semantics: repeated dispatch-offer submissions and incident/organization conversation creation continue reusing their unique existing records, but now return HTTP 200 when no new resource was inserted and HTTP 201 when creation actually occurred. The API guide records the dispatch-offer behavior. No tests, builds, lint, QA, security scans, or manual checks were run.


Evidence authorization race hardening: after the private object is uploaded and scanned, the final database transaction now locks the organization row on PostgreSQL before rechecking evidence-upload permission and committing metadata. This serializes the final authorization decision with organization suspension and membership revocation; an upload that loses access has its uncommitted object removed. No tests, builds, lint, QA, security scans, or manual checks were run.


SQLite concurrency hardening: introduced a Network write-transaction helper that acquires `BEGIN IMMEDIATE` before critical read/authorize/write flows on SQLite, while leaving PostgreSQL on its existing targeted row-lock strategy. Applied across membership, unit/device administration, telemetry, evidence review/upload/rescan, dispatch, conversation creation/messaging and read receipts. This closes stale authorization/read-to-write races that SQLite's deferred transaction behavior would otherwise leave open. No checks were run.


Transaction strategy documentation: the Network API guide now explains that SQLite uses an immediate write reservation before critical read/authorize/write workflows, while PostgreSQL uses targeted row locks and stable lock ordering. No tests, builds, lint, QA, security scans, or manual checks were run.


Conversation delivery idempotency: added an optional canonical UUID `Idempotency-Key` to message POSTs, backed by an additive nullable column and scoped unique index. Exact retries return the original message (HTTP 200); key reuse with different text returns 409; duplicate attempts do not emit duplicate audit or Redis events. The desktop composer now retains and reuses the key after uncertain network responses. The template's Jinja token sequence was unchanged, new JavaScript introduced no Jinja delimiter collisions, and the corresponding Jinja syntax skeleton parsed successfully. No tests, builds, lint, QA, security scans, or manual UI checks were run.


Membership information boundary: the signed-in user's organization collection no longer returns organizations where their membership has been revoked. Revoked membership rows remain retained for audit and authorized reinstatement, but former members do not receive organization profile details through the self-list endpoint. No checks were run.


Roadmap refresh: updated the development constraints to reflect the explicitly permitted Jinja-only validation exception, recorded dispatch reassignment and incident-resolution synchronization, and listed the remaining desktop reassignment control as pending. The API/realtime source review continues; no broader checks have been run.


Desktop dispatch workflow integration: confirmed dispatch cards now show fresh available replacement units and an administrator-only reassignment action. The action sends the optional reason, refreshes dispatch/live-unit data, and keeps the prior unit OFFLINE for operator review. No mobile source changed. Jinja token sequence remained unchanged, the Jinja syntax skeleton parsed, and the new JS was checked for delimiter collisions before push. No manual UI checks or broader tests were run.


Conversation authorization race hardening: message sends and read-receipt writes now recheck and lock active organization membership on PostgreSQL, and use SQLite's immediate write reservation. This serializes communication mutations with membership revocation and organization suspension; read-only access and the 15-second SSE reauthorization behavior remain unchanged. No tests, builds, lint, QA, security scans, or manual UI checks were run.


Communication authorization documentation: the API guide now records the membership locking applied to message sends and read-receipt writes across SQLite and PostgreSQL. No checks were run.


Dispatch lock-order correction: confirmation and reassignment now acquire PostgreSQL locks in incident → organization → dispatch → unit order, matching incident-resolution cleanup and offer creation. This removes the earlier inverse dispatch/incident lock ordering that could deadlock with incident resolution. Confirmation now also refuses to claim units without coordinates. The API guide records the stable order. No tests, builds, lint, QA, security scans, or manual checks were run.


Organization suspension dispatch synchronization: administrator suspension and evidence-quarantine suspension now cancel all pending, accepted and confirmed Network offers in the same transaction, move any assigned BUSY units to OFFLINE for operator review, and record per-offer audit events. This prevents suspended organizations from retaining live dispatch assignments. The API guide documents both suspension paths. No tests, builds, lint, QA, security scans, or manual checks were run.


Incident resolution cleanup idempotency: the core incident update workflow now repeats Network dispatch cleanup whenever an incident is saved as Resolved, even if it was already Resolved. This repairs any legacy/stale active offers on a subsequent save without affecting already-cancelled records. No checks were run.


Dispatch idempotency completion: exact retries of organization ACCEPT/REJECT decisions, administrator confirmation, reassignment and cancellation now return the persisted state with HTTP 200 when the unit/decision and note match. Conflicting actions remain HTTP 409. Dispatch decision acquires the organization authorization lock before the dispatch row lock to preserve the organization → dispatch order used by suspension cleanup. The API guide documents retry semantics. No tests, builds, lint, QA, security scans, or manual UI checks were run.


Audit idempotency refinement: repeated dispatch-offer submissions that create no new offers no longer emit empty duplicate `dispatch.offers_created` audit events. No checks were run.


Desktop message retry state refinement: successful message submissions now clear the pending idempotency key even when the user has switched conversations before the response arrives. Failed/uncertain submissions retain the key for retry. This prevents both duplicate delivery and accidental suppression of a later intentional identical message. Jinja tokens remained unchanged and the syntax skeleton parsed; no UI tests were run.


Desktop reassignment ID precision: the admin portal now sends replacement unit IDs as decimal strings rather than JavaScript numbers, preserving full 64-bit IDs without floating-point rounding. Jinja token sequence stayed unchanged; syntax skeleton and delimiter checks passed. No UI tests were run.


Desktop confirmation ID precision: the original human-confirmation selector now also submits its unit ID as a decimal string, eliminating JavaScript floating-point rounding for 64-bit IDs across both confirm and reassign. Jinja token sequence and syntax-skeleton checks passed; no broader checks were run.


Desktop message double-submit protection: the conversation send button is now disabled while a message request is in flight and restored in a finally block. This prevents rapid concurrent submissions while the retained idempotency key still handles retry after a failed/uncertain response. Jinja token structure remained unchanged; no manual UI checks were run.


Roadmap accuracy update: marked desktop dispatch reassignment UI wiring complete (manual UI acceptance remains prohibited), and clarified the sole permitted Jinja-only validation exception. The latest implementation commit recorded above is the desktop message double-submit protection; the progress record itself is updated in this commit.


Read-receipt idempotency: the conversation read watermark now advances only when a submitted message ID is greater than the stored value. Repeated or older receipts return the existing watermark without rewriting timestamps or generating duplicate audit events. The conditional upsert is shared by SQLite and PostgreSQL. No checks were run.


Application resource-boundary hardening: trusted proxy hop configuration now rejects malformed values and is capped at 10; password-hash concurrency accepts 0–16, with automatic mode capped at 8 to bound scrypt memory pressure on high-core hosts. The example environment file and production runbook document the limits and sizing guidance. No tests, builds, lint, QA, security scans, or manual checks were run.


Backup confidentiality hardening: the backup utility now restricts POSIX backup directories to 0700 and database/manifest files to 0600, applying permissions to both staged and published copies. The production runbook now requires service-account/operator-only ACLs on Windows and forbids web-served backup paths. No tests or restore drills were run.


Backup destination safety: the backup utility now defaults to `~/RescueIQBackups` and refuses any destination that resolves inside the source repository, including symlinked paths. `RESCUEIQ_BACKUP_DIR` is documented in the environment example and the runbook now describes the external-only destination rule alongside POSIX modes/Windows ACLs. No tests or restore drills were run.


Backup encryption guidance: the production runbook now explicitly requires provider-managed or volume-level encryption at rest in addition to POSIX permissions/Windows ACLs, and restricts backup access to recovery operators. No tests or restore drills were run.


Production administrator MFA: when `RESCUEIQ_ENV=production`, administrator MFA now defaults to required (TOTP enrollment/challenge), while development remains optional. The production runbook documents the requirement and advises verifying enrollment readiness before public access. No tests or manual authentication checks were run.


Device API abuse control: telemetry batch, status and heartbeat rate limits now key on a SHA-256 digest of the bearer device credential, preventing the same valid device token from bypassing quotas by changing source IPs. The status GET route now explicitly applies its GET limit (previously the generic POST default would not limit GET). A source-level route review found all GET routes with explicit GET limits. The API guide records per-device limiting. No tests or load checks were run.


Dispatch response messaging: exact retries and first-time responses now return distinct accurate messages for ACCEPT versus REJECT, instead of showing the acceptance/confirmation explanation for rejected offers. No checks were run.


Reassignment retry response accuracy: an idempotent reassignment retry now reports only the current unit ID instead of falsely labeling that same unit as the previous assignment. No checks were run.


Realtime lease clock consistency: WebSocket connection claim/refresh Lua scripts now use Redis TIME rather than gateway process clocks, preventing clock skew between gateway instances from incorrectly expiring active leases or extending stale ones. The Network API guide documents the shared Redis clock. No tests or multi-instance load checks were run.


WebSocket resource/keepalive hardening: Flask-Sock now enforces an 8 KiB maximum message size before application parsing and sends 25-second keepalive pings to detect dead peers and survive common proxy idle timeouts. The Network API guide records both limits. No tests or live socket checks were run.


Realtime and collection review milestone: source-level review of all Network API route rate-limit decorators found and fixed the device-status GET limit mismatch; device telemetry quotas now key by hashed bearer credential. Desktop collection consumers retain their existing response keys and default pages. WebSocket lifecycle protections and the relevant deployment/operations documentation have been updated. No tests, live socket checks, or manual UI acceptance were run.


Membership action idempotency: repeating an add for an already-active member with the same role, assigning a member's current role, or revoking an already-revoked membership now returns the persisted state with HTTP 200 and avoids duplicate audit writes. Conflicting roles and suspended memberships remain protected. Device revocation already had equivalent retry behavior. No checks were run.


Desktop composer data preservation: successful sends clear the message field only when it still contains the submitted text, so text typed for the next message during an in-flight request is not lost. The exact Jinja statement/expression sequence was parsed and remained unchanged; no manual UI checks were run.


Dispatch target feedback: dispatch-offer creation now includes `skipped_organization_ids` for missing or inactive organizations instead of silently omitting those targets. The API guide documents the response field. No checks were run.


Dispatch duplicate feedback: when an incident/organization offer already exists, dispatch creation now returns the existing request ID and status in `existing_offers`, including CANCELLED state, instead of reporting only zero newly created offers. Inactive/missing targets remain listed separately in `skipped_organization_ids`. The API guide documents both fields. No checks were run.


Desktop dispatch form reliability: the form now sends incident/organization IDs as decimal strings rather than JavaScript numbers, preserving 64-bit identifiers. Feedback now separately reports new offers, existing offers and inactive/missing targets. The exact Jinja statement/expression sequence parsed successfully and remained unchanged; no manual UI checks were run.


64-bit conversation identifier compatibility: Network conversation lists/messages now expose additive decimal-string ID fields alongside existing numeric fields; read-receipt writes accept decimal strings. The desktop portal uses these strings for conversation selection, message cursors and read receipts, avoiding JavaScript Number precision loss. The exact Jinja statement/expression sequence parsed and remained unchanged. No manual UI checks were run.


Network identifier precision across collections: the shared paginated response builder now adds backward-compatible decimal-string companions for every integer `id` and `*_id` field. The desktop portal consumes those fields for organization, membership, unit, device, evidence, dispatch and route actions, avoiding JavaScript Number precision loss. Message pages/read receipts also preserve string cursors. Existing numeric API fields remain for compatibility; the API guide documents the additive fields. Jinja token sequence and syntax skeleton were validated; no manual UI checks were run.


Mobile-scope guard: the shared mobile-visible organization Manage control was restored to its prior numeric-ID behavior. 64-bit string-ID handling remains limited to desktop-only Network panels/workflows; the API's additive string fields do not alter mobile rendering. No mobile layout or behavior change is retained.


Read-receipt identifier validation: decimal-string message IDs are now required to be canonical (no leading zeros), ASCII-only, and within signed 64-bit range before they are converted to database integers. No tests were run.


Mobile-scope preservation: restored the pre-existing numeric-ID behavior for the mobile-visible dispatch inbox and organization verification approve/reject controls. String-ID handling remains in desktop-only panels; no mobile layout or action behavior change is retained. Jinja statement/expression sequence remains unchanged.


Desktop dispatch selector precision: the administrator's verified-organization dropdown and checkbox list now use decimal-string organization IDs, completing the 64-bit-safe dispatch creation path. Mobile-visible organization/dispatch controls remain unchanged.


## Final implementation reconciliation
- API workflows: bounded pagination and request parsing, additive 64-bit-safe ID strings, per-device telemetry rate limits, idempotent dispatch/member/conversation/message/read-receipt actions, and consistent failure handling.
- Organization security: backend membership/role checks, revocation-aware mutation locks, owner protections, and dispatch cleanup on administrator or evidence-quarantine suspension.
- Dispatch: stable incident → organization → dispatch → unit lock order, fresh GPS/coordinate checks, confirmation/reassignment/cancellation idempotency, incident-resolution cleanup, and visibility of skipped/existing targets.
- Conversations/realtime: message deduplication, monotonic read receipts, membership-locked writes, Redis-time connection leases, 8 KiB WebSocket frame cap, 25-second keepalive, strict ticket/origin handling and bounded lifecycle.
- Operations/security: production administrator MFA default, bounded trusted-proxy and password-hash concurrency settings, private external backup destinations and file modes, plus encryption/ACL requirements in the runbook.
- Desktop portal: dispatch reassignment, exact 64-bit IDs across desktop-only controls, retry-safe message submission, and composer text preservation. No mobile layout or mobile-visible action behavior was changed.
- Source implementation roadmap is complete. External infrastructure/provider provisioning and acceptance remain blocked; automated tests, QA, merge and deployment remain prohibited/pending.


## Production infrastructure continuation — scheduled backup foundation
- Added `deploy/systemd/rescueiq-backup.service` and `deploy/systemd/rescueiq-backup.timer` on `feature/national-emergency-network`. The oneshot service runs the existing backup utility as a dedicated unprivileged `rescueiq` account, uses a root-managed environment file, applies a restrictive umask, grants write access only to the external backup directory, applies systemd filesystem/kernel/device/network hardening, and retries failed runs up to three times with a five-minute delay. The persistent timer schedules a daily run at 02:17 UTC with up to 20 minutes of randomized delay.
- Updated `docs/PRODUCTION_OPERATIONS_RUNBOOK.md` with the actual timer behavior, installation steps, environment-file and directory permissions, PostgreSQL client-tool prerequisite, first-run verification and explicit limitations.
- This is source/configuration preparation only. The timer is not installed or enabled on any host. Off-host replication, encryption-provider configuration, retention, monitoring/alerts and a genuine isolated restore drill remain unverified and require operator infrastructure.
- No tests, builds, lint, QA, security scans, live infrastructure changes, restore operations, merge or deployment were performed.

- Follow-up hardening: added a 35-minute service execution ceiling, a two-minute stop timeout and bounded retry policy; the runbook now documents journal review and host-level alerting when retries are exhausted. No runtime validation was performed.

- Backup publication integrity improvement: `scripts/backup_databases.py` now rechecks every final published database archive/file for regular-file status, exact byte length and SHA-256 after copying the manifest last. A mismatch aborts publication and cleans up the incomplete destination. The runbook describes this final-copy verification. No tests or backup/restore commands were run.


## PostgreSQL connection-pool implementation
- Replaced per-operation direct PostgreSQL connections with a lazy, per-process `psycopg_pool.ConnectionPool`. The existing adapter now borrows a pooled connection for each context and delegates commit/rollback and return-to-pool behavior to the pool context manager. An interpreter-shutdown hook closes the process-local pool during graceful shutdown.
- Pool settings are bounded and configurable: minimum size 1–16 (default 1), maximum size 1–32 (default 8), and acquisition timeout 1–30 seconds (default 5). Minimum cannot exceed maximum. Pool construction occurs lazily so a pre-fork WSGI master does not create and share a live pool across child processes; its connection manager starts without blocking application import, while connection acquisition remains bounded and the pool can retry after a database outage.
- Added `psycopg-pool` to the application requirements, documented environment settings, and added per-process connection-budget guidance to the production runbook.
- This is implementation/configuration only. No PostgreSQL service was provisioned and no pool startup, saturation, outage-recovery, concurrency or transaction tests were run. Pool sizing must be reviewed against the actual managed database connection limit before production use.


## External health-monitoring foundation
- Added `scripts/health_monitor.py` with HTTPS-only canonical-origin validation, redirect rejection, bounded HTTP timeouts, and checks for web liveness, application readiness (including database/Redis), escalation-worker heartbeat and optional realtime-gateway readiness.
- The monitor records health transitions in a private systemd-managed state directory and sends transition alerts through the existing Telegram or Slack/Discord-compatible webhook integration. Failed alert delivery leaves the prior state unchanged so the next run retries.
- Added hardened systemd oneshot/timer templates for approximately one-minute checks and documented installation on a separate monitoring host, protected alert credentials, and controlled alert-delivery verification.
- The monitor is not installed or running. It does not provision the monitoring host, external alert destination or independent monitoring provider, and does not replace storage/ClamAV, backup, performance or physical-device acceptance. No tests or live probes were run.


## Escalation-worker host deployment foundation
- Added a hardened `deploy/systemd/rescueiq-escalation-worker.service` template for the existing standalone worker. It runs as the dedicated `rescueiq` account, restarts on failure, forwards SIGTERM for graceful shutdown, and restricts writable paths to `/var/lib/rescueiq`.
- Documented persistent SQLite side-database paths, protected environment-file permissions, installation commands, worker-count constraints and the distinction between process liveness and the worker heartbeat.
- The unit is not installed or started on any host. Account, persistent storage, secrets, host supervision and live heartbeat/dispatch acceptance remain operator tasks. No tests or worker execution were performed.

- Documentation reconciliation: the runbook deployment inventory now lists the escalation-worker, backup and external health-monitor systemd service/timer templates together with the existing Render and Docker Compose assets. These remain templates only; no host services have been installed or started.

- Isolated restore hardening: `scripts/restore_backup.py` now verifies the staged copy's exact size and SHA-256 digest after copying, then runs SQLite integrity checks before publishing the destination. This closes a verification-to-copy gap; it remains untested because the requested workflow is to defer checks until explicitly requested.

- Alert delivery reliability: failed synchronous and background webhook/Telegram deliveries now release their per-alert cooldown key, allowing the external health monitor to retry on its next scheduled run instead of being suppressed for the full cooldown interval. Successful deliveries retain the existing cooldown to prevent duplicate alert floods. Not runtime-tested.

- Alert transport hardening: configured webhook destinations must now use HTTPS and cannot contain URL credentials or fragments. Alert HTTP requests reject redirects so webhook payloads and signed Telegram bot URLs are not forwarded to redirect targets. Failed delivery remains retryable. No live alert was sent and no tests were run.


## Evidence worker lifecycle and scanner operations follow-up
- Corrected the evidence-worker Compose guidance to use the application's real `RESCUEIQ_DATABASE_URL` variable rather than the unsupported generic `DATABASE_URL` name.
- Fixed a shared-client lifecycle hazard in the scheduled rescan worker: the evidence storage factory returns a process-cached boto3 client, so closing it after each record could disrupt subsequent records in the same batch. The worker now leaves the cached client open for the lifetime of its short-lived batch subprocess; process exit releases the client resources.
- Expanded the production runbook with ClamAV signature freshness/update ownership, private scanner connectivity, fail-closed behavior during signature/scanner outages, the cached storage-client lifecycle, scheduler single-instance guidance and provider-backed acceptance requirements.
- No tests, builds, lint, QA, security scans, infrastructure provisioning, merge or deployment were performed.


- Evidence worker recovery improvement: successful batches retain the configured daily interval, while failed batches and subprocess-start failures now retry on a separately bounded interval (default five minutes, configurable from 30 to 3600 seconds). The dedicated Compose template explicitly configures the five-minute retry. Evidence remains fail-closed during scanner/storage outages; retrying never marks UNKNOWN evidence clean.


## Evidence signature freshness enforcement
- Added an application-side ClamAV signature freshness gate before every evidence scan. The scanner must return a parseable `VERSION` response containing the signature database build date; unrecognized/missing dates, stale databases, materially future-dated databases, invalid settings and scanner timeouts fail closed.
- Added `RESCUEIQ_CLAMAV_MAX_SIGNATURE_AGE_SECONDS` (default seven days; bounded to one hour–30 days) and configured the dedicated evidence-worker Compose environment with the same seven-day policy. The web application must receive the same setting and private ClamAV endpoint through its own protected environment configuration.
- Updated the production runbook to explain the freshness gate and its limitations. ClamAV remains an external dependency: no scanner, signature updater, private storage or monitoring host was provisioned or verified. No tests, builds, lint, QA, scans, merge or deployment were performed.


- Evidence quarantine/recovery follow-up: the download path now persists object size/hash mismatches as `QUARANTINED` instead of merely returning a blocked response while leaving the database row marked `CLEAN`. If the affected approved verification document belongs to an active organization, the integrity failure suspends the organization, suspends active memberships, cancels live dispatch offers, takes affected BUSY units offline, and records audit events. Download authorization and CLEAN scan state are rechecked after the bounded storage read to catch concurrent rescan/revocation changes before releasing bytes.
- Scheduled-rescan parity: the worker now performs the same organization suspension, active-membership suspension, live-dispatch cancellation, BUSY-unit offline transition and audit history when a previously approved evidence document is found infected or unverifiable. Failed result persistence best-effort clears its own fenced scan claim as UNKNOWN, allowing prompt retry rather than waiting for the 15-minute lease; failure remains blocked if the database is unavailable. No runtime verification was performed.


## Realtime authorization renewal
- Added a signed WebSocket renewal frame. The browser obtains a fresh one-minute ticket from the authenticated Flask endpoint every 20 seconds; that endpoint rechecks conversation access, active membership and organization status. The gateway verifies the signature, exact same user and exact same conversation set, consumes each renewal JTI once in Redis and extends the connection only after successful validation. Invalid, replayed, expired or scope-changing renewals close the socket.
- This reduces stale WebSocket authorization from the original one-minute ticket lifetime to the 20-second renewal cadence plus transport latency. SSE fallback retains its independent 15-second server-side authorization recheck; REST polling remains authoritative. Redis/gateway failures continue to degrade to SSE or periodic REST polling rather than permitting unauthenticated local delivery.
- The Jinja token sequence in `templates/network.html` is unchanged by the JavaScript renewal addition; the edited block introduces no Jinja opener delimiters. No test suite, build, lint, QA, load test, security scan, merge or deployment was run.


## Organization invitation lifecycle
- Added `organization_invitations` persistence with unique SHA-256 token hashes, invited email, role, inviter, creation/expiry, revocation and acceptance metadata, plus an organization/expiry lookup index.
- Added authenticated owner/admin API routes to create and list invitations, revoke unused invitations, and accept invitations. Tokens are cryptographically random, stored only as hashes, returned once with `Cache-Control: no-store, private`, and expire after seven days. Acceptance requires the currently signed-in account email to match, an active organization, a live unused token and an eligible membership state; revoked memberships can be reinstated by a new authorized invitation, while suspended memberships cannot be bypassed. ADMIN members cannot invite or assign ADMIN roles.
- Invitation creation/revocation/acceptance is serialized against organization suspension with organization-first locking and records audit events. No email provider or delivery credentials were provisioned; operators must share the one-time token through an approved private channel. No tests, builds, lint, QA or runtime acceptance were run.


## Dispatch retry recovery
- Added an administrator-only retry endpoint for terminal CANCELLED/REJECTED offers. It serializes on incident → organization → dispatch, requires the incident and organization to remain active, rejects inconsistent retained unit assignments, clears terminal response/confirmation fields, and returns idempotently when the offer is already PENDING.
- Retry history preserves the original request creation timestamp and requester; the new retry is captured in a separate audit event. No unit is automatically reserved and human confirmation remains required. No tests or runtime dispatch operations were performed.


- Scanner preflight alignment: added the seven-day ClamAV signature-age setting to the Render application environment template and upgraded `scripts/check_network_readiness.py` to check clamd PING/PONG plus a parseable, non-stale signature database build date. The preflight remains read-only and does not prove malware detection, storage isolation or operational availability. The Render declaration is configuration only; no service was provisioned or deployed.
- Organization readiness: added `organization_invitations` to `/health/ready` required database tables so missing invitation schema is surfaced as not-ready rather than failing later in invitation API requests.


- Evidence monitoring: added a public, rate-limited `/health/evidence` probe that checks ClamAV reachability/signature freshness and returns only generic readiness state. The external health-monitor now probes it alongside web/database/Redis readiness, worker heartbeat and optional gateway readiness, so scanner/signature outages can generate monitored state transitions. The monitor remains a template and was not installed or run; no scanner infrastructure was provisioned.


- Evidence content validation: evidence uploads now perform structural parsing before scanning/storage. PDFs are parsed strictly and encrypted, malformed, empty and over-500-page documents are rejected. JPEG/PNG files must match their detected format, stay at or below 16 megapixels and fully decode. Added the bounded `pypdf` dependency; Pillow is already present through the existing image dependency. The existing 10 MiB cap, ClamAV signature freshness gate and SHA-256 verification remain in force. No tests or file uploads were run.


- Invitation transaction consistency follow-up: invitation acceptance now raises a dedicated conflict to roll back the complete database transaction if the final single-use invitation claim unexpectedly loses its conditional update. This prevents an organization membership from being committed without consuming the matching invitation token. No tests were run.


## Realtime dispatch synchronization
- Added a membership-scoped `/api/network/organizations/{organization_id}/dispatch-events` SSE stream. It validates bounded organization/dispatch IDs and status values, emits only minimal dispatch metadata, checks active membership before subscription and rechecks access every 15 seconds, and fails closed when shared Redis is unavailable.
- Dispatch offer creation, organization accept/reject, human confirmation, reassignment, cancellation and retry now publish organization-scoped hints after their database transactions commit. Publish failures do not roll back authoritative dispatch writes; clients recover through REST.
- The desktop Network portal listens for dispatch hints and refreshes the REST dispatch list, with a 15-second fallback refresh for missed events/outages. The new client behavior is gated to desktop widths; mobile layout and behavior remain unchanged. Jinja token sequence was unchanged and parsed successfully; no tests, builds, lint, QA or live realtime checks were run.


- Dispatch event transport follow-up: batched multi-organization offer notifications through one bounded Redis publisher connection, and hardened SSE payload parsing against non-string/unhashable status values and malformed event IDs. REST dispatch reads remain authoritative, with the desktop 15-second refresh covering lost Pub/Sub notifications. The read-only ClamAV preflight now uses separate TCP connections for PING and VERSION commands to remain compatible with daemons/proxies that close after each command. No checks or live services were run.


- Invitation revocation parity: removing an organization member now revokes all outstanding invitations for that account/email. Manual suspension, download-integrity quarantine and scheduled-worker malware/integrity quarantine also revoke all pending invitations, preventing old tokens from becoming usable again if an organization is later reactivated. Suspension/member-removal paths record invitation revocation counts where available. No tests were run.


- PDF active-content hardening: strict PDF validation now rejects catalog-level automatic actions, additional actions, JavaScript name trees and embedded-file name trees, in addition to encrypted/malformed/empty/over-500-page documents. PDF catalog indirect objects are dereferenced before inspection. This is a conservative acceptance policy; no sample files or runtime scanner were exercised.


- Incident synchronization reconciliation: the existing administrator dashboard already refreshes `/api/incidents` every five seconds, so incident status/map state remains REST-authoritative and self-recovers without depending on Pub/Sub. The new organization dispatch SSE complements this existing path. No separate incident SSE contract was introduced; live browser behavior remains unverified under the no-QA instruction.


## Staging infrastructure preparation phase — 2026-12-31

The infrastructure preparation roadmap was started from the existing PR #53 state. Work is repository-side configuration/documentation only; no external resource was provisioned.

### ClamAV staging configuration
- Updated deploy/evidence-worker/docker-compose.yml to explicitly enable clamd and FreshClam, disable the unused milter, request 24 signature checks/day, configure clamd TCP binding/port, bounded threads/queue/timeouts and log behavior, and configure FreshClam connection/receive timeouts and database testing.
- Kept scanner port 3310 private using Compose expose only (no host port publication); persistent clamav-signatures volume remains.
- Added a health check for clamd PING and the FreshClam process, aligned startup grace period with the 30-minute ClamAV startup timeout, and increased scanner memory limit to 4 GiB to match upstream ClamAV resource guidance for signature engine reloads.
- Added deploy/evidence-worker/README.md with private-host setup, app-to-scanner networking, signature freshness, fail-closed semantics, resource planning, recovery and staging acceptance steps.
- Existing scripts/check_network_readiness.py and organization_network.py provide the application-side signature-age gate, scanner health probe and fail-closed scan/upload behavior. These were inspected and preserved.
- State: READY FOR PROVISIONING. No ClamAV host, private network, DNS or scanner credentials were available; no daemon or malware-detection acceptance was run.

### Private evidence storage preparation
- Added deploy/evidence-storage/README.md covering AWS S3, Cloudflare R2 and Supabase private bucket configuration, encryption, IAM/API token scope, audit logging, no-public-access requirements and safe copy/verify/cutover/rollback migration strategy.
- Added deploy/evidence-storage/aws-evidence-bucket-policy.json as an AWS policy template denying insecure transport, public object ACLs and missing SSE-S3 request encryption. Bucket Block Public Access and Object Ownership controls still require provider-side configuration.
- Inspected the existing upload/download path: malware scan occurs before storage; object keys are server-generated and organization-scoped; AWS upload requests SSE-S3; downloads are proxied through the authorization/integrity route rather than returning public/presigned URLs. Existing digest, quarantine and audit behavior was retained.
- No live evidence was migrated and no bucket or credentials were provisioned.
- State: READY FOR PROVISIONING.

### Persistent Redis staging preparation
- Added deploy/realtime-infrastructure/docker-compose.yml with authenticated Redis, AOF everysec, periodic RDB snapshots, durable named volume, 512 MiB maxmemory, noeviction, resource limits, private internal-only network and no published host port.
- Added deploy/realtime-infrastructure/README.md describing single-host private staging, multi-host managed TLS Redis (rediss://), secret handling, monitoring, persistence and recovery.
- Connected the realtime gateway Compose service to the shared private rescueiq-realtime network; documented start order and same-host vs hosted topology.
- Added staging Redis and off-site backup variable examples to .env.example.
- Redis remains unprovisioned; no password, endpoint, TLS certificate or host was supplied.
- State: READY FOR PROVISIONING.

### WebSocket gateway staging preparation
- Added deploy/realtime-gateway/nginx-websocket.conf with TLS 1.2/1.3, WSS upgrade headers, bounded proxy timeouts, disabled buffering, request size bound and restricted readiness route.
- Updated deploy/realtime-gateway/README.md with Redis network integration, managed TLS Redis guidance, ingress setup and gateway exposure constraints.
- Existing gateway tickets, origin checks, Redis leases and health endpoints were inspected and retained.
- No DNS, TLS certificate, persistent gateway host or shared ticket secret was provisioned.
- State: READY FOR PROVISIONING.

### Encrypted off-site backup preparation
- Added scripts/replicate_offsite_backup.py. It requires a remote Restic repository and protected password file, verifies the newest local backup manifest/database checksums before upload, enforces a default 24-hour backup freshness bound, and invokes encrypted Restic backup without initializing, pruning, forgetting or deleting remote snapshots. Failures attempt an alert through the existing alerts integration.
- Added deploy/systemd/rescueiq-offsite-backup.service and .timer plus deploy/offsite-backup/README.md with one-time repository initialization, credentials, retention, isolated restore and RPO/RTO guidance.
- Existing scripts/backup_databases.py, scripts/verify_backups.py and scripts/restore_backup.py were inspected and retained.
- No Restic binary, remote repository, password file or cloud credentials were provisioned; no off-site snapshot or restore was performed.
- State: READY FOR PROVISIONING.

### Persistent readiness tracking
- Added INFRASTRUCTURE_READINESS.md with component states, files, environment variables, resource requirements, security controls, provisioning steps, verification evidence and external blockers.
- Current prepared components: ClamAV, private evidence storage, Redis, WebSocket gateway and encrypted off-site backup replication — all READY FOR PROVISIONING.
- External monitoring, operational verification and final production acceptance remain BLOCKED / NOT STARTED as detailed in the tracker.

### Execution boundaries
- No tests, builds, lint, QA, manual runtime checks, security scans or staging operations were run.
- No credentials were created or changed; no hosting was purchased; no production resources, DNS or live data were modified.
- No PR merge or deployment was performed. PR #53 remains open and draft.


- Staging runbook follow-up: added deploy/STAGING_INFRASTRUCTURE_RUNBOOK.md with the ordered private staging topology, provisioning sequence for ClamAV, evidence storage, Redis, WSS gateway, Restic backups and independent monitoring, plus acceptance evidence and explicit no-production/no-migration boundaries.
- Off-site replication hardening: reject a symlinked local backup root before resolving it, require a fresh local backup (24-hour default) before remote upload, and send a generic alert on replication failure when an alert destination is configured. Updated the runbook with service-account ownership for the mode-0600 Restic password file and alert environment requirements.
- ClamAV Compose resource alignment: set the scanner memory limit to 4 GiB and extended health-check startup grace to 30 minutes to align with initial signature download/engine startup. No container was started and no runtime checks were run.


- Evidence storage IAM refinement: added deploy/evidence-storage/aws-evidence-app-iam-policy.json granting only GetObject, PutObject and rollback DeleteObject under the private organization-evidence prefix. Bucket-wide public-access blocking, encryption and TLS policy remain provider-side provisioning requirements.
- Off-site backup integrity refinement: added scripts/check_offsite_backup_repository.py and a weekly systemd service/timer. The check validates the Restic repository and requires a recent RescueIQ-tagged snapshot; optional full data-read checks are documented for an approved off-peak window. It is not installed or run.
- Operations documentation reconciliation: updated docs/PRODUCTION_OPERATIONS_RUNBOOK.md and deploy/STAGING_INFRASTRUCTURE_RUNBOOK.md so the local backup job and separately provisioned Restic replication are accurately distinguished.


- Private connectivity reconciliation: ClamAV, Redis and the WebSocket gateway now bind their host ports only to 127.0.0.1 for host-based Flask/Nginx staging, while trusted containers use private Docker service networking. This avoids an unusable host-to-container path without exposing scanner, Redis or gateway ports on public interfaces. Documentation and the readiness tracker were updated. No ports were opened and no containers were started.


- Evidence recovery follow-up: added deploy/evidence-storage/aws-evidence-replication-config.json for approved cross-account/region replication of new private evidence object versions. Documented versioning prerequisites, dedicated replication role, existing-object Batch Replication as a separate controlled operation, disabled delete-marker replication and checksum-based restore acceptance. No bucket, replication role or live evidence was changed.


## Deployment architecture correction — Vercel + Supabase, no-purchase constraint

The owner clarified that RescueIQ must run on the existing Vercel and Supabase accounts and no hosting/subscription purchases are possible. This instruction supersedes the earlier generic private-VM/Redis/gateway/Restic provisioning plan. The primary profile is now Vercel Hobby + the existing Supabase RescueIQ project; no paid infrastructure should be proposed or provisioned.

### Account/project context inspected read-only
- Connected Vercel team reports the Hobby plan. Its team lookup did not list a Git-linked project for this repository; no project was created or deployed.
- Existing Supabase project named RescueIQ is ACTIVE_HEALTHY in ap-south-1 (Mumbai). The project listing did not expose its subscription tier, so the architecture plans against Free quotas until the owner confirms the dashboard tier.
- The existing Supabase project contains application data. Public table inventory at inspection time did not show National Emergency Network tables. No database schema, data, credentials, bucket or project setting was changed.
- No Vercel/Supabase deployment, project creation, database migration or paid resource provisioning was performed.

### Vercel serverless and Supabase database adaptation
- Added docs/VERCEL_SUPABASE_FREE_TIER_ARCHITECTURE.md with the primary topology, exact environment variables, free quotas, project safety, provisioning and acceptance gates.
- Tuned app.py for Vercel serverless: PostgreSQL pool defaults to one connection per warm function instance, requires TLS and disables Psycopg prepared statements for Supabase shared Transaction Pooler mode.
- organization_network.py now caps evidence request bodies at 3 MiB when VERCEL=1 (Vercel Function body limit is 4.5 MiB); local/self-hosted mode retains the 10 MiB cap.
- .env.example now documents Vercel's explicit ephemeral rate-limit exhibition exception, deferred scanning, one-connection pool and disabled Redis/WebSocket URLs. The memory rate limiter is per warm function instance and is not global production abuse protection.

### Zero-cost evidence malware scanning workflow
- Added RESCUEIQ_EVIDENCE_SCAN_MODE=deferred_local for Vercel. The upload route still validates type/signature/structure/size/SHA-256 but stores the object only in the private pending prefix and records scan_status=UNKNOWN with no scan timestamp.
- Approval and download remain blocked unless scan_status=CLEAN. Vercel is not configured to reach an external ClamAV endpoint.
- Added deploy/evidence-worker/docker-compose.vercel-local.yml: ClamAV + FreshClam run on the operator's local PC, port 3310 bound only to 127.0.0.1, with persistent local signature storage.
- Added scripts/run_local_evidence_scan.ps1 to start the local scanner, wait for health readiness, then run the existing bounded evidence scan worker.
- Updated scripts/rescan_organization_evidence.py: a successfully scanned pending object is copied to the normal private evidence prefix; the database object key/status are updated under the existing fenced scan claim; the pending object is deleted only after the DB transaction commits. If promotion or persistence fails, the evidence remains UNKNOWN and unapproved.
- Infected, corrupt, malformed, stale-signature or scanner-unavailable objects remain blocked/quarantined. If the operator PC is offline, pending evidence remains unavailable. This is safe but not an always-on scanner.
- Rewrote deploy/evidence-worker/README.md and the staging runbook for this workflow. The original full-host Compose scanner/worker stack remains an optional self-hosted alternative, not the Vercel profile.

### Redis, gateway and realtime
- No Redis or separate WebSocket gateway is required for the no-purchase Vercel/Supabase profile. Leave Redis and WebSocket environment variables unset.
- Existing REST polling remains authoritative and provides fallback for conversations/dispatch. Supabase Realtime Broadcast is documented as a future managed option only after implementing a secure JWT bridge for Flask's custom session auth and organization-scoped RLS policies.
- Updated realtime architecture and Redis/gateway runbooks to mark self-hosted Redis/gateway as optional alternatives, not prerequisites.

### Backups and free-tier limitations
- Supabase Free has no automatic database backups/PITR. Existing backup scripts create checksummed database backups but do not encrypt output.
- The free profile uses manual Windows pg_dump/pg_restore plus manifest verification and an encrypted copy to an already-owned separate drive/cloud destination. No destination is assumed or purchased.
- Existing Restic off-site replication remains optional only if an already-owned approved remote repository exists.
- Vercel Hobby memory rate limiting is per instance and resets across cold starts/scale-out. Supabase Free storage/database/egress quotas and project pause behavior apply. This profile is for demo/controlled staging only, not real emergency operations.

### Files updated
- app.py
- organization_network.py
- scripts/rescan_organization_evidence.py
- scripts/run_local_evidence_scan.ps1
- deploy/evidence-worker/docker-compose.vercel-local.yml
- deploy/evidence-worker/README.md
- docs/VERCEL_SUPABASE_FREE_TIER_ARCHITECTURE.md
- deploy/STAGING_INFRASTRUCTURE_RUNBOOK.md
- INFRASTRUCTURE_READINESS.md
- .env.example
- docs/NATIONAL_EMERGENCY_NETWORK.md
- docs/NETWORK_REALTIME_ARCHITECTURE.md
- deploy/realtime-infrastructure/README.md
- deploy/realtime-gateway/README.md
- render.yaml (marked optional alternative)

### Current verification and safety boundary
- No tests, builds, lint, QA, manual runtime checks, security scans or staging acceptance were run.
- No Vercel deployment, Supabase migration, storage bucket creation, secret changes, DNS changes, data migration or purchase was performed.
- PR #53 remains open and draft, unmerged and undeployed.


- Vercel evidence compatibility refinement: the upload validation message now reports the runtime-specific cap (3 MiB on Vercel, 10 MiB on self-hosted/local). The local PowerShell scan launcher now requires Supabase DB and S3 Storage settings in its .env, clears the Vercel runtime marker, forces a development-only local worker context, waits up to 30 minutes for ClamAV/FreshClam health, and aborts without changing evidence if scanner health is not reached.
- Reconciled Network and production runbooks to identify Vercel + Supabase as the no-purchase primary profile, with Render/Redis/gateway/full-host scanner stacks explicitly optional. Added Supabase Free backup limitations and manual encrypted-backup guidance.

 
## Backup encryption and disaster recovery implementation — 2026-12-31

### Source inspection and database topology
- Inspected the existing backup, verification, isolated SQLite restore, off-site replication scripts, PostgreSQL connection adapter, core app database selection, Butterfly module, Drone module, Windows scanner launcher and systemd backup service.
- Confirmed PostgreSQL mode uses one shared `RESCUEIQ_DATABASE_URL` database for core, Butterfly and Drone via `rescueiq_db.connect_database`; one full custom-format pg_dump is the correct coverage unit.
- Confirmed SQLite mode uses three distinct files: core `rescueiq.db`, Butterfly `butterfly_effect.db`, Drone `drone_rescue.db`, each with an environment override. Missing configured SQLite files now fail instead of being silently skipped.
- Documented that SQLite's three independent online backups do not form a cross-database atomic snapshot; per-database timestamps are recorded.

### Implemented repository changes
- Updated `scripts/backup_databases.py` to emit manifest v2 with database identity, backend, schema/data coverage, snapshot start/completion timestamps, byte size and SHA-256. PostgreSQL mode captures the shared database once; SQLite mode requires and backs up all three configured files.
- Updated `scripts/verify_backups.py` to preserve manifest v1 compatibility, validate v2 metadata and enforce the expected complete database identity set for each backend.
- Added `scripts/backup_crypto.py`: RIBK v1 authenticated envelope using AES-256-GCM, 32-byte key, CSPRNG 12-byte nonce, 16-byte tag, canonical JSON header as AAD, key ID, plaintext size and SHA-256. Encryption verifies source backups first; decryption authenticates before extraction, rejects unsafe TAR entries, validates manifest/database integrity, and refuses output replacement.
- Added exclusive key generation with Windows current-account ACL restriction and POSIX mode 0600 checks. Key rotation uses separate key files/key IDs; old keys must remain protected while matching backups are retained.
- Added `scripts/backup_and_encrypt.ps1` for Windows backup, manifest verification, encryption, authenticated decrypt/verify and opt-in plaintext directory removal after successful verification.
- Added `scripts/decrypt_backup.ps1` for authenticated isolated recovery without changing live database paths.
- Added `scripts/restore_postgres_backup.py` for explicit PostgreSQL recovery into a pre-created empty isolated database. It checks the exact target name, refuses the manifest source DB and configured live DB, checks target emptiness, uses a single-transaction restore without --clean/--create, and writes a recovery audit JSON file.
- Existing `scripts/restore_backup.py` remains the SQLite isolated-directory copy workflow; it does not attach or overwrite a live database.

### Documentation and operational boundaries
- Updated `INFRASTRUCTURE_READINESS.md` with actual coverage, RIBK format, key generation/storage/rotation, Windows commands, isolated recovery commands, proposed (unmeasured) RPO/RTO, retention and unverified status.
- Existing Restic remains an optional separately encrypted off-site replication path when an already-owned repository is available; no new paid destination is assumed.
- Plaintext cleanup is opt-in and is not claimed as secure erasure on SSDs, snapshots, journals or cloud-sync systems. Temporary archive cleanup is best-effort; interrupted host/power operations may require operator cleanup of hidden partial files.
- No key, credential, backup, encrypted artifact or restore database was created. No encryption/decryption command was executed.

### Remaining work / blockers
- Add Windows operator runbook details and key/recovery guidance to the off-site backup README and production operations docs.
- Reconcile the old generic backup instructions with the new manifest v2/encryption workflow.
- Inspect/adjust restore audit behavior for SQLite and ensure backup workflow's success reporting is consistent.
- Operator must generate and securely escrow a key, install PostgreSQL client tools where needed, execute a backup, store encrypted output on separate owned media, and confirm retention destination.
- No encryption/decryption verification, automated tests, builds, lint, QA, security scans or database restore drills were run. No external resources were provisioned, no live DB changed, no PR merge or deployment performed.
- Current state: implementation in progress; repository-side code and core recovery path are added, documentation reconciliation and final source-only refinements remain.

### Final source-only hardening follow-up
- Added repository ignore rules for database dumps, encrypted RIBK files, partial artifacts, key files and local backup directories.
- Added Windows operational commands and recovery boundaries to the off-site backup and production operations runbooks; corrected the PostgreSQL/SQLite shared-vs-separate database description.
- Added isolated SQLite restore audit metadata and PostgreSQL restore audit output. PostgreSQL restore keeps passwords out of the pg_restore process argument list by using libpq environment variables.
- Hardened RIBK extraction publication for Windows by validating in staging, copying data files first and the manifest last, and removing incomplete destination directories on failure.
- Hardened key creation to fail closed if Windows ACL setup cannot be applied, and reject symlinked source inputs, in-repository key/output paths and key files stored beside backup media.
- Source-only inspection confirmed app.py, butterfly_engine.py, drone_rescue.py and rescueiq_db.py database selection. PostgreSQL mode is one shared DB; SQLite mode is three files. No source execution or test command was performed.
- Current implementation commits on the feature branch include: 62731bb, 0bbebc6, 37522a2, 51c74a5, 1c094eb, a10018d, 201a93c, 45fca17, 80e635a, b290654, 45bf251, 02163b2, 4d8fd7f, 5f00cab, aa25c4f, f04d0b1, 2fd685e, b7c7581, 50ac874, 92e8a42 and b9d4d7a.
- No tests, builds, lint, QA, security scans, encryption/decryption operations, database restore drills, live database changes, external provisioning, merge or deployment were performed.

- Final hardening: recovery key paths are rejected when they overlap source/encrypted backup media, generated key ACL setup fails closed, and the PowerShell authenticated verification directory is isolated under the current user's temporary directory. Stale temp directories after a hard interruption still require operator cleanup.
- Latest additional commits: 195cd7a and 557f72d. All commits were written directly to the authorized feature branch; no merge or deployment was triggered.
 

## Backup automation and recovery finalization — source implementation checkpoint

Current phase: Backup Encryption, Scheduling, Retention and Recovery.

- [x] Add a single-job encrypted backup orchestrator with exclusive lock creation, bounded retry count/delay, durable job/audit identifiers and explicit failed-attempt records.
- [x] Sequence database snapshot creation, manifest/database verification, AES-256-GCM encryption, authenticated decrypt-to-temporary verification, inventory registration and retention invocation.
- [x] Add a rebuildable encrypted-backup inventory. Discovered envelope files are marked UNVERIFIED; only the orchestrator can register a completed/authenticated record after decryption and manifest verification.
- [x] Add inventory fields for backup ID, DB identities, creation time, format version, encryption/key-version ID, size, completion, integrity status, storage location and recovery status.
- [x] Add conservative daily/weekly/monthly count retention, maximum-age and storage-pressure controls. Deletion requires an authenticated inventory record and a fresh decrypt/manifest verification; the newest known-good backup is always protected. Unknown/incomplete records are never candidates.
- [x] Add append-only JSONL recovery/job audit records with operation IDs, timestamps, outcome, failure reason, integrity/decryption/restoration state and operator label where available. Secret-like fields are filtered; audit files use restrictive creation mode on POSIX.
- [x] Add Windows Task Scheduler registration for daily or weekly execution, start-when-available, duplicate-instance suppression and bounded restart attempts.
- [x] Update the systemd daily persistent timer/service to call the encrypted orchestrator rather than the plaintext-only backup script.
- [ ] Configure actual host paths, protected key, account ACLs and schedule on the Windows/server host.
- [ ] Inspect Windows NTFS ACLs and verify interruption, low-disk, file-lock and process-exit behavior (not performed; operational checks remain prohibited).
- [ ] Run an authorized real encrypted backup and isolated DB restore drill (not performed; explicitly prohibited in this phase).

Operational status: IMPLEMENTED / READY FOR OPERATIONAL VERIFICATION. No test suite, build, lint, QA, security scan, encryption command, decryption command, or restoration drill was run. No successful host backup or restore is claimed. The systemd timer and Windows Task Scheduler registration are repository assets only; neither schedule was installed or enabled on a host.

Commits in this phase:
- `af032b6843b0736f9cf871af69d81eea6d76b097` — Windows Task Scheduler registration.
- `55b4fbeaa0c5e4ba98d6a734ff83056ea9fbd2bd` — systemd encrypted orchestrator service.
- `a239b7a234249b29e191dcd7c968ff5d3552bcce` — persistent daily systemd timer.
- `83f66c8dd4e695cf564ab6377f5caaaa9b90425e` — inventory, audit and guarded retention.
- `9c0a4fc52cc349c3abd4325ddab79646ca13b97c` — serialized encrypted backup orchestrator.
- `224821c7bcdfde34edd3f2df36647d752141728c` — coordinate retention with active backup lock.


### Finalization checkpoint — current source-level implementation

The backup automation roadmap now has source implementations for scheduling, serialized job execution, bounded retries, authenticated encryption workflow, inventory reconciliation, guarded retention, recovery audit records, Windows Task Scheduler registration and a systemd daily timer/service. SQLite and PostgreSQL restore entry points now emit lifecycle audit events. The Windows decrypt wrapper creates a sibling in-use marker so retention can skip a file during that wrapper-managed recovery.

Current status:
- Scheduling: IMPLEMENTED; host registration/enabling CONFIGURATION PREPARED.
- Retention: IMPLEMENTED; host policy/ACL configuration CONFIGURATION PREPARED.
- Inventory: IMPLEMENTED; rebuilt legacy inventory rows remain UNVERIFIED until authenticated recovery evidence exists.
- Recovery audit: IMPLEMENTED as protected local append-only JSONL plus restore-specific records; independent immutable/WORM storage is NOT STARTED.
- Windows operational reliability: IMPLEMENTED source guards and Task Scheduler wrapper; actual ACL, disk-full, forced-termination and file-lock acceptance READY FOR OPERATIONAL VERIFICATION.
- Encrypted workflow: IMPLEMENTED in source; no actual job was run in this phase.
- Isolated restoration drill: CONFIGURATION PREPARED; no drill performed.
- Tests, builds, lint, QA, security scans, encryption/decryption operations and restoration drills: NOT RUN by instruction.
- PR #53 remains open/draft. No merge or deployment.

Latest backup-finalization commits:
- `1fbee8ed34e8f7c24de76a64ced5e2503093e8de` — PostgreSQL recovery lifecycle audit.
- `c4c9cd937e4c8c72f6ac955faed17665941689fc` — mark encrypted files in use during PowerShell recovery.
- `c4303251f90821e8fb9efb049a759e8d7643203e` — enforce age/storage retention while preserving the newest known-good copy.
- `1f82fec59f9dd1f155d7807c0d9d472569086617` — allow retention to run inside the serialized backup job.
- `6cd7f5abb9afd2a26c7dd6f6f87a28c96b37af8b` — SQLite recovery lifecycle audit.


Inventory reconciliation follow-up: `scripts/reconcile_backup_inventory.py` now marks missing inventory paths, flags duplicate backup IDs as ineligible, and registers orphaned RIBK files only as UNVERIFIED. It does not silently promote or delete them. The orchestrator now handles SIGINT/SIGTERM by unwinding its job lock and leaving incomplete artifacts unregistered for operator review. These are source changes only; no signal, reconciliation or retention execution was performed. Latest commits: `e33d8f61aaddecaa732e817e7a19961ecb45c8e1` (graceful scheduler shutdown), `e8b6f07b85be77db4fbbe288b18bcc7b43510346` (environment settings), `6d14d87368e538cae3ffbae3996661f0b376e62e` (inventory reconciliation).


Windows ACL preparation and scheduler state-path alignment: the Task Scheduler registration script now applies restrictive NTFS ACLs to the recovery key, plaintext backup root, encrypted root and audit/state root (registering identity plus SYSTEM), and passes the selected state directory to the orchestrator. This is prepared code only; the script was not executed and Windows ACLs were not inspected. Commits: `f46f25342569244f9eea6f941785f37bcf9693c0`, `f9f3148b63e1a54eaf9317a5346e3704e5622e80`, `dc6f86cd6337ac23c95afc0cda269cae2ea6d310`.


## Operational backup and disaster-recovery acceptance — 2026-12-31

### Inspection checkpoint
- Inspected PR #53 head `d1bd444b6f1cc0addce8679584875954d92a0106` on `feature/national-emergency-network`.
- Reviewed database backup/manifest verification, RIBK AES-256-GCM encryption/decryption and key handling, orchestrator locking/retries, inventory/reconciliation/retention, recovery audit, Windows Task Scheduler PowerShell, systemd service/timer, SQLite and PostgreSQL restore utilities, `INFRASTRUCTURE_READINESS.md` and this progress file.
- Confirmed that scheduler and recovery scripts are repository-side assets, not proof of host configuration or successful execution.
- Confirmed the active deployment constraint remains the no-purchase Vercel + Supabase profile. Windows local/owned staging is the practical backup operator path; systemd is only for an already-owned authorized Linux host.

### Actual operational status
- Windows Task Scheduler: CONFIGURATION PREPARED; not registered on a host.
- systemd: CONFIGURATION PREPARED; service/timer not installed or enabled.
- Windows execution account and effective NTFS ACLs: BLOCKED pending access to an authorized staging Windows host and confirmation of the approved task identity/logon model.
- Interruption handling: source guards IMPLEMENTED; process interruption, restart, low-disk and file-lock behavior NOT VERIFIED.
- AES-256-GCM backup: source implementation PRESENT; actual key provisioning and encrypted backup execution BLOCKED.
- Inventory and recovery audit: source implementation PRESENT; no actual backup inventory/audit evidence exists.
- Isolated restoration drill: BLOCKED pending an actual encrypted artifact, matching protected key, synthetic staging data and a new empty isolated restore target.
- RPO/RTO: not measured; current targets remain proposals only.

### Work performed in this checkpoint
- Reconciled the readiness matrix with the actual difference between implemented source, prepared configuration, host provisioning, execution and verification.
- Added exact Windows Task Scheduler registration inputs and Linux systemd preparation commands, with explicit non-production and no-purchase boundaries.
- Documented the Windows task-account/logon and effective-ACL checks that cannot be established from repository source alone.
- Added a concrete interruption and restore-drill evidence sequence, with a clear prohibition on production restoration.
- Corrected malformed Windows PowerShell command examples in the readiness document.

### Not performed
No test, build, lint, QA, security scan, runtime check, Windows ACL query, Task Scheduler registration, systemd installation/enablement, backup command, encryption/decryption command, database connection, interruption simulation, inventory reconciliation, retention run or restoration drill was executed. No credentials or keys were available in this session. No production service, database, schedule, backup, DNS or provider resource was modified.

### Current blocker
The remaining acceptance steps require an authorized non-production Windows or already-owned Linux host, a protected recovery key, approved staging database access, separate owned backup storage and an empty isolated recovery target with synthetic expected records. Continue source/document preparation independently, but do not fabricate evidence or mark operational acceptance complete.

PR #53 remains open and draft, unmerged and undeployed.


### Scheduler environment handoff refinement — 2026-12-31
- Source review found that standalone backup scripts read database configuration from process environment variables, but a Windows Task Scheduler process does not inherit an interactive PowerShell session's environment.
- Updated `scripts/backup_databases.py` to load repository-local `.env` through `python-dotenv` with `override=False`, so explicit task/service environment values retain precedence and a protected local config file can supply the DB topology.
- This does not expose or commit `.env`; it remains ignored and must be ACL-restricted for the scheduled identity.
- No local environment file was read, no credential inspected, no task registered, no database contacted and no backup/encryption/restore executed. No tests or QA were run.


### Windows scheduled configuration secret-file protection
- Extended `scripts/register_backup_task.ps1` to restrict the repository-local `.env` file when present, because the standalone backup process can now load DB configuration from it.
- The script rejects a reparse-point `.env` rather than applying ACL changes through a link.
- This is source preparation only. No Windows ACL command was run, and the effective permissions on a real host remain unverified.


### Recovery audit writer interruption hardening
- Replaced the recovery JSONL audit writer's stale-file exclusive lock with an OS-released advisory lock: POSIX `flock` and Windows `msvcrt` byte-range locking.
- A crashed audit writer should no longer strand the audit path behind an orphaned lock file; the persistent lock file remains on disk by design.
- Inventory and retention locks still use exclusive-create lock files and remain subject to documented stale-lock inspection after a hard crash.
- No Windows/Linux runtime check or test was run; behavior remains unverified pending staging acceptance.


### PostgreSQL isolated-restore target guard refinement
- Strengthened the live-target comparison to ignore PostgreSQL username and compare host, port and database name, preventing a different role from bypassing the configured-live target guard.
- Expanded the empty-target check to include user relations, routines, user-defined types and non-default user schemas.
- Host aliases/proxies can still obscure physical database identity; the operator must use a genuinely separate isolated staging database. The script is defense-in-depth, not authorization to restore into production.
- No database was contacted, no restore was executed and no tests/QA were run.


### Environment inspection and Task Scheduler identity hardening — 2026-12-31

- Inspected the execution environment available to this session. It is an isolated Linux container (root inside the container), not the user's Windows host; Windows PowerShell, Task Scheduler and NTFS ACL tools are unavailable. No user Windows filesystem or RescueIQ working tree is mounted.
- Read-only Supabase project listing shows the existing RescueIQ project is ACTIVE_HEALTHY in ap-south-1, but it is not designated as a staging project. It was not queried for tables or data and will not be used for backup/restore without explicit staging designation and authorization. A separate unrelated project is inactive.
- Reconfirmed PR #53 is OPEN, DRAFT and UNMERGED on `feature/national-emergency-network`. No deployment was started.
- Source review found the Windows scheduler registration script previously inherited the identity of the person running registration. Updated it to require an explicit dedicated `-RunAsUser`, support either an interactively credentialed account or pre-provisioned gMSA, set limited run level, grant named-root/key ACLs to that task identity plus SYSTEM, and refuse same-name task replacement unless `-ReplaceExisting` is supplied.
- Updated `INFRASTRUCTURE_READINESS.md` with exact regular-account and gMSA registration examples, environment inspection results and the distinction between source preparation and host provisioning.
- Status: Task Scheduler script = IMPLEMENTED / CONFIGURATION PREPARED; actual task = BLOCKED pending authorized Windows host and pre-provisioned task identity. Actual NTFS ACLs = BLOCKED pending host access. Actual backup/encryption/inventory/audit/restore evidence = BLOCKED pending approved staging DB, protected key, separate backup destination and isolated restore target.
- Not performed: no PowerShell execution, task registration, account creation, ACL query/change on a user host, tests, lint, build, QA, security scan, database connection, backup, encryption/decryption, inventory execution, interruption simulation or restore. No secrets were read.


### Recursive NTFS ACL preparation refinement — 2026-12-31

- Further hardened `scripts/register_backup_task.ps1`: named backup, encrypted-backup and state directory trees now receive recursive inheritance removal and explicit full-control grants only for the selected task identity and SYSTEM.
- The script checks sensitive directory trees for reparse points and fails closed rather than applying recursive ACL changes through an unexpected link. The key and repository `.env` remain individually restricted.
- Updated `INFRASTRUCTURE_READINESS.md` to remove the outdated statement that the task runs as the registering account and to describe the dedicated account and recursive ACL behavior accurately.
- This remains source preparation only. The recursive ACL behavior has not been executed or verified on Windows; effective access paths and permissions must still be inspected on the authorized staging host. No tests or runtime checks were run.


### NTFS explicit-ACE removal refinement — 2026-12-31

- Source review identified that removing inherited permissions alone does not necessarily remove pre-existing explicit ACEs for other principals.
- Updated the Windows ACL preparation routine to reset existing ACL entries on each protected file/tree first, then remove inherited permissions and grant access to only the selected task identity and SYSTEM. Directory trees are processed recursively; reparse points cause a fail-closed stop.
- Updated readiness documentation to describe the stronger ACL sequence accurately.
- This is not evidence of effective Windows ACL security: the commands have not been executed on an authorized host and must be inspected there. No unrelated directories are targeted by the script. No tests/runtime checks were run.


### Recovery audit JSONL delimiter correction — 2026-12-31

- Source inspection found that the recovery audit writer contained over-escaped Python string literals: records would append the two literal characters `\\n` instead of a newline, and the Windows lock-file initializer wrote a literal backslash-zero sequence rather than a NUL byte.
- Corrected both literals so audit records are newline-delimited JSONL and the Windows advisory lock file is initialized with the intended single-byte NUL.
- This is a source correction only. Existing audit files, if any, have not been inspected or migrated; no audit event was written and no Windows locking behavior was executed. Tests and runtime checks remain intentionally unrun.


## Cloud-native infrastructure review — 2026-12-31

- [x] Read-only inspection of the existing Vercel Hobby team and project; confirmed `rescueiq-command-center` exists, Flask framework and Mumbai region are configured, and no duplicate project is needed.
- [blocked] Existing Vercel project is not linked to `talhaali404/RescueIQ`; connected Vercel Git integration returned no GitHub namespace/repositories. The available integration cannot attach this existing unlinked project. Owner must authorize/connect GitHub in Vercel before automatic branch previews can work.
- [x] Read-only inspection of existing Supabase RescueIQ project; confirmed active/healthy, populated PostgreSQL 17 database, 9 applied migration records, private evidence bucket, Vault, pg_cron, pg_net and pgcrypto.
- [x] Confirmed the existing escalation schedule is cloud-side Supabase Cron (every 30 seconds); five latest recorded executions succeeded.
- [x] Confirmed no Supabase Edge Functions are deployed, no tables are in the Supabase Realtime publication, and no National Emergency Network tables exist in the current live public schema.
- [x] Confirmed the branch currently creates Network schema at application initialization; a formal additive PostgreSQL migration is required before production use.
- [x] Inspected Vercel environment variable names/scopes only. Values were not decrypted. Existing production and preview DB URL entries and evidence storage settings exist, but connection details and bucket mapping remain unverified. Per-instance memory rate limiting is enabled in production and must be removed for operational production.
- [x] Recorded the audit and cloud-only blockers in `docs/CLOUD_NATIVE_INFRASTRUCTURE_AUDIT.md` and superseded the previous PC-dependent tracker instructions in `INFRASTRUCTURE_READINESS.md`.
- [ ] Next: inspect and extract the Network schema into version-controlled additive PostgreSQL migrations, then design cloud-only malware scanning and backup workflows. Do not apply migrations to the existing populated Supabase project without explicit staging/production authorization.
- [blocked] Do not run tests, builds, lint, QA, security scans, or deployment checks under the current workflow constraint. Do not merge or deploy. Keep PR #53 open/draft.

No cloud resources, credentials, DNS, database schema/data, or deployments were changed during this inspection. Only documentation commits were pushed to the authorized feature branch.


## PostgreSQL migration boundary and Network schema — 2026-12-31

- [x] Extracted the complete Network table/index inventory from `init_organization_schema()`: 12 tables and 14 indexes (including the message-idempotency and confirmed-unit uniqueness indexes).
- [x] Added `migrations/postgresql/003_national_emergency_network.sql` as an additive PostgreSQL migration with foreign keys, compatibility columns, fail-closed evidence scan state, RLS enabled, direct `anon`/`authenticated` table privileges revoked, and backend `service_role` policy/grants.
- [x] Changed `app.py:init_db()` so PostgreSQL/Vercel cold starts no longer execute schema DDL; local SQLite initialization remains unchanged.
- [blocked] Migration is source-prepared only. Do not apply it to the existing populated Supabase project until an isolated, explicitly designated staging target and verified pre-migration backup exist.
- [ ] Next: inspect cloud malware scanning worker/container assets and design a managed cloud execution path with private quarantine, idempotent scan claims, signature freshness, retry/fail-closed behavior, and no PC dependency.
- [ ] Then: design independent cloud backup/export, encryption/key custody, off-site replication, and isolated restore. Confirm provider backup entitlement and an independent destination before implementation.
- [blocked] No tests, builds, lint, security scans, or runtime migration verification were run. No database changes, cloud resource creation, deployment, or merge. PR #53 remains open/draft.


## Cloud-only malware scanning boundary — 2026-12-31

- [x] Confirmed the Supabase organization plan is Free; automatic provider backups/PITR are not available on the observed plan. Independent cloud backup destination and KMS/key escrow are absent.
- [x] Confirmed Vercel team plan is Hobby; this is not an accepted commercial/agency production tier for real emergency organizations.
- [x] Updated the upload route to reject deferred_local scanning in Vercel and production. No production evidence can be parked waiting for a workstation worker.
- [x] Updated .env.example and evidence scanning, cloud architecture, staging, and backup documentation to make local ClamAV/backup scripts development-only and define cloud-only requirements.
- [blocked] Cloud scanner provider/endpoint and privacy approval are not available. Uploads remain fail-closed until an approved scanner is integrated.
- [blocked] Supabase Free backup entitlement and no independent destination/KMS prevent a verified cloud DR implementation without an approved cloud provider and any required spend authorization.
- [ ] Next: prepare a provider-neutral cloud scanning integration contract and cloud job orchestration; then prepare cloud backup export/encryption/replication interfaces. No external resource creation or paid provisioning without approval.
- [blocked] No tests/builds/lint/security scans/runtime acceptance were run. No database migration was applied. PR #53 remains open/draft; no merge/deployment.


## Provider-neutral cloud malware scanner adapter — 2026-12-31

- [x] Added authenticated HTTPS cloud scanner client support for /health and /v1/scan.
- [x] Rejects HTTP endpoints, malformed configuration, redirects, invalid JSON, unknown verdicts, stale signatures, and SHA-256 mismatch; scanner outages fail closed.
- [x] Health endpoint checks cloud scanner readiness when configured; local ClamAV remains development-only.
- [x] Added scanner provider/version/signature timestamp columns to the Network PostgreSQL migration and SQLite development schema; upload and rescan paths persist scanner metadata where available.
- [x] Added cloud scanner contract documentation and placeholder environment variables; no secrets or credentials were created.
- [blocked] No privacy-approved cloud scanner provider/service endpoint or token is available. The adapter is source-ready but not operationally provisioned.
- [ ] Next: design and implement the cloud backup job/export/encryption interface; independent destination and KMS selection remain external blockers.
- [blocked] No tests/builds/lint/security scans/runtime acceptance were run. No migration was applied, no cloud resources were provisioned, and no deployment/merge occurred. PR #53 remains open/draft.


## Cloud backup and disaster recovery design — 2026-12-31

- [x] Added docs/CLOUD_BACKUP_AND_DISASTER_RECOVERY_DESIGN.md with a cloud-only backup/export, AES-256-GCM envelope encryption, KMS key wrapping, independent object storage, retention, replication, failure-state, and isolated restore design.
- [blocked] Supabase Free has no automatic backups/PITR; no independent cloud destination, managed KMS, cloud job platform, or isolated restore target is configured.
- [blocked] External provider selection, budget approval, and service credentials are required before provisioning any billable resource.
- [ ] Next: inspect Supabase Auth and RLS model for a secure Realtime authorization bridge; maintain REST polling fallback until verified.
- [blocked] No tests/builds/lint/security scans/runtime acceptance were run. No migration applied, no backup created, no cloud resource provisioned, no merge/deployment.


## Shared PostgreSQL global rate limiting — 2026-12-31

- [x] Added rescueiq_rate_limit_storage.py implementing a custom limits Storage backend for fixed-window atomic counters in Supabase PostgreSQL.
- [x] Production with PostgreSQL automatically selects rescueiq-postgres:// unless an approved shared Redis URI is configured.
- [x] Limiter keys are SHA-256 hashed; no raw IP/user key is stored. Expired counters have a Supabase pg_cron cleanup migration.
- [x] In-memory fallback now requires both Vercel and DEMO_MODE; the existing Vercel flag alone no longer bypasses production shared storage.
- [x] Added migrations/postgresql/004_rate_limit_storage.sql. It is source-prepared only and has not been applied.
- [ ] Next: inspect custom Flask authentication and Supabase Auth readiness; define a secure path to private Realtime without exposing service-role credentials.
- [blocked] No tests/builds/lint/security scans or runtime acceptance were run. Migration not applied; no deployment/merge.


## Realtime authorization review and escalation hardening — 2026-12-31

- [x] Read-only identity inventory shows 3 custom RescueIQ users and 0 Supabase Auth users. The Flask session model has no Supabase JWT bridge.
- [x] Added docs/REALTIME_AUTHORIZATION_READINESS.md. Realtime remains disabled; keep SSE/REST polling fallback and do not publish sensitive tables or grant authenticated access prematurely.
- [x] Inspected escalation function definition: it is not SECURITY DEFINER, but has no pinned search_path. Added migrations/postgresql/005_harden_escalation_search_path.sql setting pg_catalog, public.
- [blocked] No account migration, Auth provider, JWT signing configuration, or Realtime RLS bridge is authorized/configured. No user accounts or auth settings changed.
- [blocked] Migration 005 is prepared only; no live DB DDL applied. No tests/builds/lint/security scans/runtime acceptance.


## Vercel environment scope review — 2026-12-31

- [x] Confirmed separate production and preview RESCUEIQ_DATABASE_URL entries exist; values were not decrypted, so actual DB identity separation remains unverified.
- [x] Confirmed RESCUEIQ_ENV=production and DEMO_MODE=0 are shared across preview/production; preview remains hardened but is not separately profiled.
- [x] Identified SECRET_KEY, CRON_SECRET, and RESCUEIQ_CRON_SECRET as shared secret entries targeting preview and production. Separate preview-only secrets are required before enabling untrusted branch previews; no secret was decrypted or changed.
- [x] Confirmed evidence S3 credentials are separately scoped per environment; bucket/endpoint config is shared and not yet matched to the actual bucket.


## Network migration source reconciliation — 2026-12-31

- [x] Performed a static column-name comparison between the original Network schema initializer and migration 003: all 12 source tables and all original columns are represented in the migration; scanner metadata/compatibility columns are additive.
- [x] Compared index names: all 12 original indexes are present; two additional uniqueness indexes cover message idempotency and confirmed-unit uniqueness (14 total).
- [blocked] This was source comparison only. No SQL migration was executed against Supabase and no schema/runtime validation was performed.


## Supabase RLS and Storage inspection — 2026-12-31

- [x] Read-only inventory found 16 public tables, all with RLS enabled and policies present; none use FORCE RLS.
- [x] Existing public policies are backend service_role-only; no direct authenticated-user/organization policies exist. This matches Flask backend access but blocks private Realtime until Auth/RLS integration.
- [x] storage.objects has RLS enabled and no policies; the evidence bucket is private and accessed by server-only S3-compatible credentials that bypass Storage RLS.
- [blocked] Runtime database role is unknown because the Vercel DB URL was not decrypted. Verify whether it uses postgres owner and provision a dedicated least-privilege backend role before production emergency operations.


## Android cloud build preparation — 2026-12-31

- [x] Inspected Android module configuration: AGP 8.7.3, Kotlin 2.0.21, compile/target SDK 35, min SDK 26, foreground location service permissions, and existing Keystore/offline telemetry implementation.
- [x] Added field-device/android/gradle.properties with AndroidX and Gradle settings.
- [x] Added a manual-only GitHub Actions debug APK build workflow (JDK 17, Android SDK 35, Gradle 8.9) and documented its artifact output.
- [blocked] Workflow was not dispatched; no build, APK, emulator test, or physical-device acceptance is claimed. No production signing/distribution configured.


## Cloud-native Vercel + Supabase reinspection — 2026-12-31

- [x] Re-inspected the existing Vercel team/project, environment-variable names/scopes, Supabase organization/project, migration history, public RLS inventory, evidence bucket, Cron schedule, Realtime publication, and Supabase issue findings using read-only provider access.
- [x] Confirmed the existing Vercel project is `rescueiq-command-center`, Flask, Mumbai `bom1`, with existing domains. No duplicate project was created.
- [blocked] Vercel Git deployment context returns zero linked projects for the team. The existing project cannot be re-linked using the available tool. Owner must authorize GitHub integration and connect the existing project to `talhaali404/RescueIQ` in the Vercel dashboard. No deployment is authorized.
- [x] Confirmed Supabase RescueIQ project is ACTIVE_HEALTHY, PostgreSQL 17.12, Mumbai, and the owning organization is on Free plan.
- [x] Confirmed the existing private evidence bucket `rescueiq-organization-evidence` exists with a 10 MiB limit and PDF/JPEG/PNG allowlist; no duplicate bucket created.
- [x] Confirmed 16 existing public tables all have RLS enabled, none FORCE RLS, and current policies are backend service_role-only. No live schema or data was changed.
- [x] Confirmed 9 applied migrations; Network migrations 003–005 are not applied and Network tables are absent from live public inventory.
- [x] Confirmed an active Supabase Cron escalation job runs every 30 seconds; the Realtime publication remains empty.
- [x] Confirmed Supabase Security Advisor still reports mutable search_path on `public.rescueiq_process_escalations()`; migration 005 remains unapplied.
- [x] Updated the cloud-native readiness tracker and architecture documentation. Historical Windows/local worker/backup instructions are explicitly superseded and are not valid production architecture.
- [blocked] Secret values were not decrypted. Existing environment-variable names/scopes are visible, but actual DB URL identity, storage credential/bucket mapping, secret correctness, and preview/production isolation remain unverified.
- [blocked] Supabase Free lacks automatic backups/PITR; independent cloud backup destination, managed KMS, cloud backup runner, scanner provider, and isolated restore environment are not provisioned. Billable provisioning requires owner approval.
- [ ] Next: continue Vercel and Supabase configuration/source review; prepare least-privilege backend DB role and environment matrix. Then continue cloud-only scanner and backup job interfaces without provisioning paid resources.
- [blocked] No tests, builds, lint, QA, security scans, runtime acceptance, migration, resource creation, deployment, or merge was performed in this reinspection cycle. PR #53 remains open/draft.


## Cloud production readiness gates — 2026-12-31

- [x] Added server-side private Storage HeadBucket readiness check using configured Supabase S3 credentials; credentials remain server-only.
- [x] Added cloud scanner readiness check requiring HTTPS, bearer auth, a ready response, and fresh signature metadata.
- [x] Production /health/ready now requires Network schema, PostgreSQL rate-limit table, evidence bucket connectivity, and cloud scanner readiness; missing dependencies fail readiness closed.
- [blocked] No live readiness endpoint was called. Bucket mapping/credentials were not decrypted; cloud scanner URL/token are not configured. No provider runtime verification.


## Monitoring and alerting review — 2026-12-31

- [x] Inspected application alert helper and Vercel environment names. No Telegram, Slack, Discord, or monitoring webhook destination is configured.
- [blocked] No approved alert recipient/destination exists; no test alert sent and no delivery claimed.
- [ ] Configure and verify cloud alerts for Vercel/Supabase, scanner, backup, retention, replication, and recovery jobs after an owner-approved destination is provided.


## Production runtime and cloud malware-scanner source hardening — 2026-12-31

- [x] Hardened `app.py`: hosted production no longer loads a developer `.env` file and now fails fast unless `RESCUEIQ_DATABASE_URL` selects Supabase PostgreSQL. SQLite remains a development/demo backend only, regardless of production host.
- [x] Hardened `organization_network.py`: production and Vercel must use the configured authenticated HTTPS cloud scanner; local ClamAV fallback is explicitly disabled in production. Missing cloud scanner configuration fails closed.
- [x] Added `deploy/cloud-scanner/` container source implementing the existing RescueIQ cloud scanner HTTP contract using ClamAV, FreshClam signature refresh, private Unix socket, non-root container, authenticated requests, SHA-256 verification, 3 MiB request cap, bounded concurrency, signature-age checks, and fail-closed responses.
- [x] Added a Google Cloud Run service template with startup/liveness probes, 4 GiB memory, bounded scale/concurrency, Secret Manager token reference, and always-allocated CPU for signature refresh. This is a template only; no cloud project/resource, secret, image, service, or IAM binding was created.
- [blocked] Cloud Run scanner deployment requires an approved cloud project, Artifact Registry, Secret Manager secret, runtime identity/IAM, endpoint ingress/auth decision, and explicit approval for ongoing billable min-instance/CPU/memory usage. Vercel scanner URL/token are not configured.
- [ ] Next: continue Vercel configuration/environment matrix and Supabase least-privilege DB role review; then prepare cloud backup/export runner and KMS envelope workflow.
- [blocked] No tests/builds/lint/security scans or container build were run in this coding increment. No database migration, cloud provisioning, deployment, or merge. PR #53 remains open/draft.


## Cloud-only infrastructure implementation increment — 2026-12-31

- [x] Added `docs/VERCEL_ENVIRONMENT_MATRIX.md`: 32 Vercel variables inventoried by scope without decrypting values. Confirmed separate Preview/Production DB URL entries, but shared SECRET_KEY/cron/base URL and shared evidence bucket/endpoint/region configuration require owner-reviewed separation.
- [x] Added `deploy/cloud-scanner/`: Cloud Run ClamAV/FreshClam scanner container, authenticated health/scan API, private Unix socket, non-root runtime, bounded upload/concurrency, SHA-256 byte verification, signature freshness, fail-closed behavior, Cloud Run service template and deployment runbook.
- [x] Production runtime hardening: production requires Supabase PostgreSQL on any host; production does not load developer .env; local ClamAV fallback is disabled for production and Vercel.
- [x] Added `deploy/cloud-backup/`: Cloud Run Job for PostgreSQL 17 consistent public-schema export, shared-snapshot per-table row counts, private evidence export, streaming AES-256-GCM with fresh DEK/nonce, KMS wrapping/version metadata, GCS create-only upload, read-back authenticated verification and VALID marker.
- [x] Added isolated restore job: source/target project separation checks, empty target guard, KMS/GCM authentication, evidence byte restoration into target bucket, pg_restore single transaction, row-count/constraint verification and audit.
- [x] Added integrity-aware retention and independent GCS replication jobs, with shared per-backup generation-guarded operation locks across restore/retention/replication.
- [x] Added primary/replica Cloud Run Job templates and Cloud Scheduler runbook. All resources remain templates; no GCP project, resource, secret, IAM binding, scheduler, bucket, KMS key or billable service was created.
- [blocked] Vercel existing project is unlinked from GitHub. Owner must connect the existing `rescueiq-command-center` project to `talhaali404/RescueIQ`; available Vercel tools cannot safely re-link this existing project.
- [blocked] Cloud Run/GCS/KMS/Secret Manager/Cloud Scheduler and an independently administered replica project require provider approval and ongoing costs.
- [blocked] No isolated non-production Supabase target, private target evidence bucket or target DB credentials are available; no migration or restore was run.
- [ ] Next: add CI build/import/smoke acceptance for cloud scanner and backup containers, then continue Supabase least-privilege DB/RLS design and realtime auth bridge.
- [blocked] No test/build/lint/security scan or runtime acceptance has been performed for the new cloud service source yet. PR #53 remains open/draft; no merge/deployment.


## Supabase live security audit — 2026-12-31

- [x] Read-only inspected active RescueIQ Supabase project, PostgreSQL version, public RLS flags, policies, role bypass flags, table grants, Storage bucket, migrations, publication tables and Security/Performance/Health Advisors.
- [x] Confirmed existing private evidence bucket is already provisioned (10 MiB, PDF/JPEG/PNG).
- [x] Confirmed all 16 existing public tables have RLS enabled but only broad service_role policies; anon/authenticated have no SELECT grants. `postgres` and `service_role` bypass RLS. The exact Vercel DB login role remains unknown because secret values were not decrypted.
- [x] Confirmed Network schema absent from live database; migration 003 remains unapplied.
- [x] Confirmed no Realtime publication tables and no custom realtime/storage RLS policies.
- [x] Found active Security Advisor warning: `public.rescueiq_process_escalations()` has `proconfig=NULL` despite migration 005 being recorded. New forward migration required; no live change made.
- [blocked] Need dedicated non-BYPASSRLS app role and BIGINT custom-session identity bridge before tenant-aware RLS. Direct `auth.uid()` is incompatible with existing BIGINT IDs without a bridge.
- [blocked] Need isolated non-production Supabase project for Network migration, RLS, Storage and restore acceptance.
- [blocked] Need fix escalation function search_path via a new forward migration; Supabase CLI migration generator is not installed in this session and the live project must not be altered without approval.
- [blocked] Need private Realtime channel policies, publication tables and secure JWT bridge.
- [x] Added `docs/SUPABASE_RLS_GAP_ANALYSIS.md` with exact observed state and next actions.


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


## CI follow-up — 2026-12-31

- [x] Added Vercel OIDC authentication unit tests to Cloud Infrastructure CI; corrected the CI invocation to `python -m pytest` after the first run exposed a repository import-path issue.
- [x] Cloud backup/restore/retention/replication source validation passed on the latest inspected run.
- [ ] Cloud scanner ClamAV readiness/EICAR smoke test still running; prior run was cancelled by newer commits.
- [ ] Android debug APK build still running after correcting the removed legacy SDK tools package.
- [ ] Production Hardening resilience suite still running; dependency audit and multi-worker HTTP load tests pending.
- [ ] Recheck the latest run conclusions after jobs complete. No local tests were run in this turn.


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
- [ ] Run security, failure, backup, encryption and isolated restore acceptance in a non-production environment.
- [x] Added `docs/CLOUD_NATIVE_PRODUCTION_ARCHITECTURE.md` as the current source of truth. Old local-host instructions are explicitly marked historical/superseded.

### CI status

The previous Production Hardening run found 27 failures, 168 passes and 5 skips. Source/test fixes have been pushed for the identified issues, including the AES-GCM InvalidTag handling, production startup checks, Postgres-backed rate-limit expectations, SSE JSON import, realtime handler registration, valid PDF test fixtures, ClamAV signature-version preflight, backup manifest size assertions, and dependency audit upgrade to `pypdf>=7.4.2,<8`. Latest GitHub Actions runs are queued/pending; no new passing result is claimed yet. The Android workflow's legacy SDK `tools` package issue was fixed; the new build is pending.

No production migration, cloud resource provisioning, secret replacement, merge, or deployment was performed.


## Cloud backup automation feasibility and recovery safeguards — 2026-12-31

- [x] Re-inspected PR #53, branch head and the current backup/encryption/inventory/retention source. PR remains OPEN, DRAFT and UNMERGED.
- [x] Re-inspected the active RescueIQ Supabase project, Vercel project and Vercel environment-variable names without decrypting any secret values.
- [x] Confirmed Supabase Free has no provider-managed daily backups or downloadable backups; its documented manual export path is supabase db dump.
- [x] Confirmed the existing deploy/cloud-backup implementation is Cloud Run/GCS/KMS-specific and requires services outside the approved Vercel + Supabase-only footprint. It remains a template, not an operational service.
- [x] Confirmed no Supabase Edge Functions are deployed, no backup-specific Vercel environment variables exist, and the existing private evidence bucket shares the source Supabase project failure domain.
- [x] Added docs/CLOUD_BACKUP_VERCEL_SUPABASE_LIMITS.md documenting the verified platform constraints, unsafe partial-export risks, decision paths and accurate acceptance states.
- [blocked] Do not implement a partial table exporter or label same-project Storage as off-site. A complete consistent PostgreSQL export, independent destination, independent key custody and isolated restore target are not available in the current approved footprint.
- [blocked] Owner decision required: accept temporary manual exports on Free, approve Supabase Pro provider backups, or explicitly authorize an external managed backup execution/destination/KMS stack. No paid service or external resource was created.
- [ ] Next: continue non-destructive Vercel/Supabase security and operational readiness review; keep production data untouched. No deployment or merge.


## Live Supabase security-advisor follow-up — 2026-12-31

- [x] Re-ran the live Supabase Security Issues check. It reports one warning: public.rescueiq_process_escalations has a mutable search_path.
- [x] Read the live function definition and pg_proc catalog. The function is owned by postgres, is not SECURITY DEFINER in the inspected definition, but pg_proc.proconfig is NULL.
- [x] Compared the live migration history and source. Migration 005 (harden_escalation_search_path) is recorded as applied, yet the catalog setting is absent; the original migration's expected effect is therefore not present in the live catalog.
- [x] Added forward migration migrations/postgresql/006_reassert_escalation_search_path.sql, which reapplies the pinned path and contains an in-migration catalog assertion that fails if PostgreSQL does not persist the setting.
- [blocked] No approved isolated staging database exists and the active populated RescueIQ project is not an approved migration target. Migration 006 has NOT been applied; the live warning remains unresolved pending an approved non-production target and later owner-authorized migration execution.
- [ ] After migration execution in approved staging, verify pg_proc.proconfig and rerun Supabase Security Issues; do not mark the warning fixed based only on the SQL file.


## National Emergency Network — Priority 1 development increment (2026-12-31)

- [x] Inspected the current branch ref and confirmed it points to commit `3ee05fc20d8699aeb7c9c60be8ee7af69e6a4846` before this increment. PR #53 remains OPEN and DRAFT.
- [x] Reviewed the existing AI classifier, Gemini/local fallback, incident intake transaction, incident audit event and incident-detail explanation flow before modifying code.
- [x] Added `incident_intelligence.py` with category confidence reporting, separate severity-strength heuristic, uncertainty handling and explainable report-risk indicators.
- [x] Added bounded recent-incident similarity checks, repeated same-account submission indicators, contradictory/negated wording indicators and past-event time-reference indicators.
- [x] Integrated the assessment into the existing incident-creation transaction and persisted the metadata in the existing audit event and AI explanation field. No new database schema or migration was introduced.
- [x] Preserved human control: confidence and risk indicators never reject a report or automatically declare it fake.
- [x] Added `docs/AI_INCIDENT_INTELLIGENCE.md` describing behavior, safety boundaries and limitations.
- [ ] Remaining within Priority 1: structured operator review states/actions for suspected, unverified and confirmed incidents; broader location-consistency evidence; representative labelled data and confidence calibration. These require further development and later acceptance.
- [ ] Testing and calibration are not performed in this increment. No pytest, build, lint, QA, security scan or runtime check was run.
- [ ] Priority 1 is NOT complete; continue with its remaining development before moving to Priority 2.
- [x] No templates, CSS, JavaScript or mobile layouts were changed.
- [x] No merge, deployment, production database change, paid service purchase or government data transmission was performed.

Commits in this increment:
- `51e80fff00f61ed4e64c31690519556d3dc2cf92` — explainable incident confidence and report-risk indicators.
- `a18274ec538223976842748041a1357b31f38e5b` — integrate AI confidence and report-risk review into intake.
- `c74e350a830e0d24cc0edd16df2469ce8418c496` — expand explainable incident review indicators.
- `aadf4128beaf98e7be1658390d011647979a1653` — document AI confidence and report-risk indicators.


## Priority 1 follow-up — human incident verification states (2026-12-31)

- [x] Added an administrator-only, authenticated and CSRF-protected incident review endpoint supporting SUSPECTED, UNVERIFIED and CONFIRMED.
- [x] SUSPECTED decisions require a short evidence-based operator note; all state changes are recorded as append-only incident audit events.
- [x] Added audit labels/field labels so review decisions appear in the existing incident audit history.
- [x] Kept the initial state UNVERIFIED; AI confidence and automated indicators cannot promote an incident to SUSPECTED or CONFIRMED.
- [ ] A dedicated operator-facing review control is still pending; the backend endpoint and audit trail are present, but the desktop incident-detail UI does not yet expose a review form.
- [ ] Priority 1 remains in progress. No tests, builds, lint, QA, security scans or runtime checks were run.


## Priority 1 follow-up — desktop operator review controls (2026-12-31)

- [x] Added a desktop administrator review panel to the incident detail page with SUSPECTED, UNVERIFIED and CONFIRMED actions.
- [x] Added an evidence-note field and client-side requirement for SUSPECTED; the server independently enforces the same requirement.
- [x] Wired the controls to the authenticated CSRF-protected review endpoint with pending, success and error feedback.
- [x] Display the latest saved verification state and retain the decision in the existing incident audit history.
- [x] Validated the updated incident template with the Jinja parser: PASS.
- [x] Kept changes desktop-only; no mobile-specific CSS or behavior was changed.
- [ ] No application tests, build, lint, QA, security scan or runtime check was run, per the standing instruction.
- [ ] Priority 1 remains in progress; model calibration, stronger location/time consistency evidence and operator queue filters remain.


## Priority 1 follow-up — GPS/location consistency evidence (2026-12-31)

- [x] Compare recent incidents with the same normalized location label and available GPS coordinates.
- [x] Flag a review indicator when matching labels have GPS points more than 3 km apart, with the prior incident reference and approximate distance.
- [x] Pass the current report coordinates into the intelligence assessment; missing coordinates simply skip this signal.
- [x] Keep the signal non-blocking and explicitly require operator confirmation of address/map pin.
- [ ] The 3 km threshold is a heuristic and needs evaluation against representative Pakistan address/location data.
- [ ] Priority 1 remains in progress; confidence calibration and dashboard review queue/filtering remain.
- [ ] No tests/build/lint/QA/security scan/runtime verification was run.


## Priority 1 follow-up — command-center verification queue (2026-12-31)

- [x] Load the latest administrator verification decision per incident from the existing append-only audit events.
- [x] Add a desktop-only verification-state filter to the command-center incident register.
- [x] Display a compact verification badge alongside the incident title on desktop; preserve the existing table column structure.
- [x] Hide the new filter and badge below the desktop breakpoint so mobile layout/behavior remains unchanged.
- [x] Narrow exact duplicate matching to reports sharing the same reporter or normalized location, reducing false duplicate flags across unrelated places.
- [ ] Priority 1 remains in progress; model confidence calibration, better geospatial evidence and broader operator workflow remain.
- [ ] No tests/build/lint/QA/security scan/runtime checks were run.


## Priority 1 follow-up — confidence evaluation tooling (2026-12-31)

- [x] Added an offline CSV-based confidence evaluation utility using only the Python standard library.
- [x] Added accuracy, Brier score for predicted-category correctness, expected calibration error, confidence-bin summaries and true-category counts.
- [x] Added strict input validation and documented that the metrics are only meaningful for representative, independently human-labelled data.
- [x] Documented dataset governance, leakage avoidance, held-out evaluation and limitations; no synthetic labels or dataset were fabricated.
- [ ] Runtime confidence remains explicitly uncalibrated until an approved representative labelled dataset is supplied and evaluated. This utility does not fit or apply a calibration transform.
- [ ] No tests, build, lint, QA, security scan or runtime execution was performed, per the standing instruction.
- [ ] Priority 1 remains in progress.

Commits:
- `de4b39ae676bf83ee0793619ef1cd2dab0f60938` — add offline confidence evaluation utility.
- `4ac8c73d93800fb63a138d1f34ffff1a0e641d8b` — document confidence evaluation workflow.


## Priority 1 documentation reconciliation (2026-12-31)

- [x] Updated the incident-intelligence documentation to match the implemented administrator incident-detail review actions and desktop verification-state filter.
- [x] Documented the current GPS location-label mismatch heuristic and its unevaluated 3 km threshold.
- [x] Replaced stale statements that implied the review UI/filter did not yet exist, and clarified the remaining triage-queue limitations.
- [x] No application behavior or UI was changed in this increment.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run.
- [ ] Priority 1 remains in progress; calibration still depends on representative human-labelled data and later acceptance.

Commit:
- `cc3cd8598f2e67038b96c38dcbd69756f279c4e7` — reconcile incident intelligence documentation.

## Priority 1 follow-up — citizen/AI category disagreement signal (2026-12-31)

- [x] Pass the citizen-selected category into the incident assessment without changing the AI classification or existing category selection behavior.
- [x] Add a non-blocking audit/explanation indicator when the citizen-selected category differs from the AI suggestion.
- [x] Explicitly frame disagreement as a human review prompt, not misuse, fraud or grounds for rejection.
- [x] Reconcile the AI incident-intelligence documentation with the implemented GPS mismatch signal, desktop review controls/filter, and the remaining lack of a dedicated SLA-based triage queue.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run, per the standing instruction.
- [ ] Priority 1 remains in progress; calibration and local geospatial heuristics still require representative data and acceptance.

Commits:
- `a51ac6700083fe073610b0487531ef8a638905f9` — add citizen/AI category disagreement indicator.
- `d8a303a229c0b573173baaf9d92c848cb78b290e` — pass citizen category into assessment.
- `089de704f7c6373cde94633a603bd1c2deaba2ba` — reconcile incident intelligence documentation.


## Continuation checkpoint — 2026-12-31 (session handoff)

- [x] Re-fetched PR #53 metadata: OPEN, DRAFT, UNMERGED; branch `feature/national-emergency-network`; observed HEAD `74fc18c94035a7dc499392ce312eaabec5870a7a`.
- [x] Reconciled the user-provided three workstreams with the current branch progress and infrastructure readiness documentation.
- [x] Confirmed AI Incident Intelligence source already contains explainable confidence/risk indicators, bounded duplicate checks, GPS/location-label mismatch, citizen/AI category disagreement, administrator verification states and desktop review controls, plus an offline CSV confidence-evaluation utility.
- [x] Confirmed confidence calibration remains uncalibrated until a representative independently human-labelled dataset is supplied; do not fabricate labels or auto-label reports as fake.
- [x] Confirmed repository production architecture supersedes a Windows Task Scheduler production workflow: production must not depend on the developer PC, local Windows workers, local database, local Redis or local filesystem. Windows scripts may remain for development only.
- [x] Confirmed a Supabase Cron escalation job exists; it is not a backup scheduler and does not establish backup/DR readiness.
- [x] Confirmed Backup/DR templates are not equivalent to provisioned cloud infrastructure or a completed restore. The current Vercel Hobby + Supabase Free footprint does not provide a complete supported PostgreSQL export execution path, independent off-site destination, independent KMS/key custody or isolated restore target.
- [ ] AI Incident Intelligence remaining source development: operator review queue completeness and stronger location consistency, without treating heuristic indicators as fraud verdicts.
- [ ] Backup/DR remaining cloud implementation: only proceed within an explicitly approved cloud execution/destination/key-custody footprint; do not create partial database exports or imply same-project object storage is off-site.
- [ ] External dependencies requiring owner choice/approval: dedicated cloud backup runner and independent object destination, managed key custody/KMS, staging restore target, and representative human-labelled incident data.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run in this continuation.
- [x] No merge, deployment, production migration, secret read/decryption, resource provisioning or paid service purchase was performed.

This is a handoff checkpoint, not completion. Resume from the actual latest PR head and these progress files; preserve all existing changes and continue independent source-level work.

## Priority 1 follow-up — active incident review age analytics (2026-12-31)

- [x] Added admin analytics aggregation for active incidents in the selected date range, using the latest append-only human verification audit event to count UNVERIFIED, SUSPECTED and CONFIRMED states.
- [x] Added 15-minute, 60-minute and 4-hour elapsed-age buckets plus the oldest active incident age. The desktop analytics page surfaces UNVERIFIED, SUSPECTED, over-60-minute and oldest-active indicators.
- [x] Kept the indicators informational: they do not alter verification state, classify reports as false, auto-escalate, or trigger dispatch. They are not response-time guarantees.
- [x] Kept changes to the desktop analytics presentation; no mobile-specific behavior or layout was changed.
- [x] Parsed the updated analytics template with the Jinja parser after the edit: PASS.
- [ ] Assignment, ownership handoff, SLA policy configuration and a dedicated triage queue remain future implementation work. No labelled calibration data is available in this source increment.
- [ ] No application tests, build, lint, QA, security scan or runtime check was run, per the standing instruction.
- [x] No production database, provider resource, merge or deployment was changed.

Commits:
- `5f52012308d388f2de726389192fc564170b3794` — add incident triage age metrics to admin analytics.
- `2ece77505ef183e9b9e9534c63fbfa7167730e63` — show active incident review age metrics on desktop analytics.


## Priority 1 follow-up — auditable triage ownership handoff (2026-12-31)

- [x] Added an administrator-only, CSRF-protected incident triage assignment endpoint. An incident may be assigned to an active administrator or returned to the unassigned queue.
- [x] Validate the incident is active and the target account currently has the administrator role; resolved incidents reject assignment changes.
- [x] Record every ownership change and optional handoff note as an append-only incident audit event, including previous/new owner IDs and the assigning administrator ID.
- [x] Added desktop-only incident-detail controls to assign, hand off or clear triage ownership. The UI states explicitly that triage ownership does not change dispatch or verification.
- [x] Added audit-history labeling for triage ownership events and updated AI intelligence documentation.
- [x] Parsed the complete modified incident template with Jinja: PASS. Scanned the added template fragment for accidental `{#` collisions: none found.
- [ ] Dedicated triage queue filtering, workload balancing, configurable SLA policy and notifications remain incomplete.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run.
- [x] No production infrastructure, database, merge or deployment was changed.

Commits:
- `5d575018f8ecae2562c3c9447c4437f3e4053bcc` — add audited triage ownership API.
- `94cfea29f395b3ce80446e62feaf27686abf8400` — add desktop assignment controls.
- `7fccee405a695e00a20238e8b88b7b86f97cca76` — wire assignment interactions.
- `a1ba6f7017d05dd5a1a99767abb3c028ed4283d0` — style desktop triage ownership controls.


## Priority 1 follow-up — command-center triage ownership filters (2026-12-31)

- [x] Load the latest triage ownership audit event per incident into the command-center register without introducing a mutable assignment table.
- [x] Add a desktop-only filter for all owners, a selected active administrator, or unassigned incidents.
- [x] Display the current owner badge on desktop incident rows; preserve mobile layout and behavior.
- [x] Reuse append-only audit events as the source of truth, including explicit clear/unassign events.
- [x] Updated AI incident-intelligence documentation. Parsed the modified filter/row Jinja fragment: PASS; no `{#` delimiter collisions found in the added fragment.
- [ ] Dedicated queue pagination, workload balancing, configurable SLA policy and notification delivery remain incomplete.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run.
- [x] No production infrastructure, database, merge or deployment was changed.

Commits:
- `fe3d9076dac8c2f5956ccd45c9c527cfff19d2fe` — load triage owners into command center.
- `8900ced5aa4e6b03185b3e76b9e5e00a6ab84e19` — add desktop triage owner filter.
- `e783ab4ed7d961645a579fe812cc8e3ece208923` — style owner badges.


## National Emergency Network follow-up — Android confirmed-dispatch alerts (2026-12-31)

- [x] Added a bearer-authenticated read-only field-device endpoint that returns only confirmed assignments bound to the enrolled unit, excludes resolved incidents, caps each page at 20 and uses a monotonic dispatch-ID cursor.
- [x] Kept dispatch authority with human administrators: the field device cannot accept, reject, confirm or alter a dispatch through this endpoint.
- [x] Added Android WorkManager polling of the confirmed-dispatch feed, bounded response parsing, Android notification-channel delivery and encrypted-state cursor persistence guarded by the active device credential identity.
- [x] Added Android 13+ notification permission request during credential setup. If notification permission is absent or disabled, the client does not advance the dispatch cursor, allowing a later retry.
- [x] Documented the delivery limitation: polling occurs when the existing WorkManager sync runs (periodic cadence at least 15 minutes); it is not push delivery or an emergency-grade latency guarantee.
- [x] Updated National Emergency Network API docs, Android field-device README and device client contract.
- [ ] Android SDK build and physical notification/device acceptance remain unverified and prohibited until the final acceptance phase.
- [ ] Mobile push, voice calling and group calling remain incomplete; provider-backed realtime push/voice requires an approved provider and credentials.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run.
- [x] No production resources, merge or deployment were changed.

Commits:
- `afe8bf41897a1794a26dfeb237c9f86cc083f0fc` — add authenticated confirmed-dispatch feed.
- `9093175c5cf50868d5734426bc46cd6e90478f01` — add Android confirmed-dispatch notifications.
- `adc54d244d7fecc78bd96edab1b4ffe8c2bc08da` — request notification permission.


## Priority 1 follow-up — triage ownership workload analytics (2026-12-31)

- [x] Extended the admin analytics query to load the latest ownership audit event for active incidents in the selected date range.
- [x] Aggregated workload only for accounts that currently retain the administrator role; demoted/deleted owners are counted in the unassigned/inactive-owner bucket.
- [x] Added a desktop ownership distribution table with per-admin active incident counts and an unassigned/inactive-owner total.
- [x] Preserved the human-only assignment model; workload metrics do not auto-assign, escalate or dispatch.
- [x] Parsed the complete modified analytics template with Jinja: PASS; no `{#` collisions.
- [ ] Dedicated triage queue pagination, workload balancing, configurable SLA policy and notifications remain incomplete.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run.
- [x] No production infrastructure, database, merge or deployment was changed.

Commits:
- `f3e6fba801f697d6b9aba6b7c2c43b7e680f6fcf` — add active triage ownership workload aggregation.
- `b7931c63ec887cc277c706b47e522896a56c9227` — count workload only for current administrators.
- `19773b3b751ed2d431182d62a1c6487978f994f8` — calculate unassigned active workload.
- `4584570793ed1b3a047c14bf62ccc43a18946830` — show workload distribution.
- `dc06fca78dcd6f48de999f9c1e634289da4717c3` — stabilize owner ordering.


## National analytics follow-up — verified resource inventory by district (2026-12-31)

- [x] Added admin analytics aggregation for registered response units under ACTIVE verified organizations, grouped by province and district.
- [x] Counts total units, fresh AVAILABLE units (last GPS update within two minutes), BUSY units and units not currently fresh/available.
- [x] Added current inventory totals and a district-level table to the desktop analytics page.
- [x] Explicitly scoped the data to RescueIQ's registered organizations; it is not a national census, government integration, or guarantee of operational capacity.
- [x] Parsed the new Jinja fragment: PASS; no `{#` delimiter collisions.
- [ ] Authorized NDMA/PDMA API adapters and external agency data remain blocked pending documented API specifications, authorization and credentials.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run.
- [x] No production infrastructure, database, merge or deployment was changed.

Commits:
- `1c208aebcf6453b23e2f9f2c0761afee6ab85edc` — add verified response-resource analytics query.
- `b6c307ad028006806cef319ee2418b4c29b6c946` — add district resource snapshot to analytics.


## Backup/DR follow-up — enforce independent replica project ownership (2026-12-31)

- [x] Hardened the cloud replication job to reload primary and replica GCS bucket metadata before copying.
- [x] Refuse replication when either bucket's project number is missing or both buckets belong to the same GCP project; bucket-name difference alone no longer passes the independence check.
- [x] Updated the cloud-backup runbook and infrastructure readiness record.
- [ ] Source code only: no independent GCP project, bucket, service account, IAM grant, schedule, transfer or restore target has been provisioned. This remains BLOCKED BY EXTERNAL DEPENDENCY.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run.
- [x] No production infrastructure, merge or deployment was changed.

Commit:
- `3ddf402ccbd6fbaa9ac05e341a912a013e4bea89` — enforce cross-project ownership for backup replicas.


## Priority 1 follow-up — dedicated AI triage queue and SLA automation (2026-12-31)

- [x] Added administrator-only `/admin/triage` with database-side incident search (ID/title/category/location), severity/category/status/latest-verification filters, confidence-method/uncertainty filters, deterministic sorting and 25-row server-side pagination.
- [x] Queue defaults to active incidents; resolved incidents can be explicitly selected. Latest review and owner metadata use correlated latest-audit lookups so historical audit entries do not multiply incident rows.
- [x] Added a desktop command-center link to the dedicated queue and a separate administrator SLA policy editor.
- [x] Added severity-based review and response SLA policies in existing `app_settings`, administrator-only configuration, bounded minute values and append-only policy audit events.
- [x] Queue rows calculate UTC review and response deadlines from incident creation time and label pending, approaching (80%), breached, resolved or unknown states.
- [x] Integrated approaching/breached SLA notifications into the existing scheduled escalation processor. `escalation_history` acts as an idempotency ledger per incident/event type; only a newly inserted event generates administrator notifications.
- [x] Existing new-incident administrator notifications remain on the existing notification path. Human verification and dispatch authority are unchanged.
- [x] Parsed the full new triage queue and SLA templates with Jinja; parsed the changed dashboard fragment and checked for `{#` collisions. No full test/build/lint/QA/security scan or runtime verification was run.
- [ ] Dedicated SLA-status filtering and a separately configured notification recipient/quiet-hours policy remain follow-up work. SLA defaults are code defaults until an administrator saves explicit values.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run, per standing instruction.
- [x] No production DB, provider resources, merge or deployment were changed.

Commits:
- `26a992eda4e1bb1da4b7c45d8b2e3017a0e1c752` — add paginated administrator AI triage queue.
- `65221bd1eb4167ca8c0d4c2f4988fc92217436c2` — add triage queue interface.
- `48a282545da93a20053eb20c7a4abcbc19e8bfe3` — correct active/unverified filtering.
- `08c791462fd093a77645b84f8d5dc2e284db18c6` — link command center to triage queue.
- `603d2bd51a98372a20e2d6d4bd1d09f0671ea5c5` — add administrator SLA policy configuration.
- `d5c6a5e875bbcf6686b89a828c9d010da0e22ae7` — calculate review and response SLA states.
- `877badcb725155a0b8fcdaafc6b103285b4dcd0d` — add SLA policy editor UI.
- `77e09a728e9e81c86bdb3abc3ed0295cd83986a4` — show SLA states in triage queue.
- `c960292c249c010d21e0f1af4aa213ec21a324cc` — integrate idempotent SLA notifications.
- `7a50b8aad87793723a60aa7a25e33da6d79fc828` — document triage queue and SLA workflow.

This checkpoint records source implementation only; no operational SLA scheduler or notification delivery acceptance is claimed.


## Priority 1 and 2 follow-up — SLA filtering and Android confirmed-dispatch inbox (2026-12-31)

- [x] Added server-side review/response SLA approaching and breached filters using the current severity-specific policy deadlines; filter query parameters persist across pagination.
- [x] Extended the unit-scoped confirmed-dispatch API with bounded incident description, coordinates and dispatcher/confirmation notes. Existing active-device, active-organization, unit ownership, confirmed-only and unresolved-incident restrictions remain in place.
- [x] Android WorkManager now stores new confirmed dispatch records in a bounded 100-item encrypted in-app inbox before advancing the dispatch cursor; dispatch IDs are deduplicated and notifications remain available.
- [x] Added an Android in-app read-only inbox view showing incident details, location/coordinates and confirmation metadata.
- [x] Updated Network and Android documentation to distinguish confirmed assignments from pending organization-level offers.
- [ ] Android accept/reject of pending offers is deliberately not implemented with a device bearer credential: the API requires a human OWNER/ADMIN/DISPATCHER membership. Secure human mobile authentication/session support and a corresponding authorization contract remain required.
- [ ] Android SDK build, notification delivery and physical-device acceptance remain unverified. No build or test was run.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. No production resource, merge or deployment was changed.

Commits:
- `30efc022488f751412eef61220a375581f5432f9` — add server-side triage SLA status filters.
- `0b8ecb40e979b7b20057701a2e06944328f63308` — expose SLA status filters.
- `73f9a397a9241bea5f2464adef93488cb44d3a17` — extend confirmed dispatch details.
- `72ea64fb603500202b6659dba4205ed4240fa69b` — persist confirmed assignments in encrypted inbox.
- `330da4bb67bcc46b2dc64c00525d76ed3b509057` — add Android in-app inbox UI.
- `e3764b8d3e3900be62eeac627ed45ff16a6e633e` — harden inbox parsing.
- `1a3b8a0d1b6c29574e31c309734f173931b71d5e` — fix inbox line-break rendering.
- `81a4e6cea5dedc53512862a609302c81fa122105` — document Android inbox.
- `1982c3e22b174097fe088c69a237cac90f1a357e` — document Network API contract.

This checkpoint records source implementation only; Android build/physical-device acceptance is not claimed.


## Priority 1 follow-up — confidence dataset provenance import (2026-12-31)

- [x] Extended the offline confidence evaluator with optional `--require-provenance` mode.
- [x] Audited imports require unique incident IDs, pseudonymous non-email reviewer IDs, timezone-aware ISO 8601 review timestamps and a non-empty label-source identifier.
- [x] Updated evaluation documentation with the provenance CSV contract, privacy boundaries and explicit limitation that provenance fields do not independently prove reviewer qualification or annotation independence.
- [x] No labelled records, fabricated examples as training data or performance metrics were added. Runtime confidence remains uncalibrated.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run.

Commits:
- `b3f590b0f9b0b8db6cfe20f95ac28d2e8a5bb5b2` — add provenance-validated human label dataset import.
- `e397e30efd07ce3ab2716154218869508ab16d60` — document audited dataset import.


## Follow-up corrections — SLA filters and notification-independent inbox sync (2026-12-31)

- [x] Added database-side filters for approaching/breached review and response SLAs, using each severity's current policy; pagination preserves the selected SLA filter.
- [x] Changed Android dispatch polling so notification permission is no longer a prerequisite for inbox synchronization. Validated confirmed assignments are persisted to encrypted state and the cursor advances even when OS notifications are disabled; OS notification delivery is conditional on permission and app notification settings.
- [x] Updated Android documentation to state that already-cursored items remain available in the in-app inbox but are not replayed as OS notifications if permission is granted later.
- [x] Refreshed AI intelligence documentation to remove the stale statement that the dedicated triage queue/SLA workflow is not yet implemented.
- [ ] Pending-offer accept/reject still requires secure human mobile authentication; unit device credentials are not treated as organization membership credentials.
- [ ] Android SDK build/physical-device acceptance and scheduler notification delivery remain unverified. No tests/builds/QA/security scans were run.

Commits:
- `30efc022488f751412eef61220a375581f5432f9` — add server-side triage SLA status filters.
- `0b8ecb40e979b7b20057701a2e06944328f63308` — expose SLA status filters.
- `66892a787f3a01dffb3f6fd335028c99bf39e83d` — keep encrypted inbox sync independent of notification permission.
- `9c1810b6c4e9d556c70eccf012c6b8668aa29042` — clarify notification-disabled inbox behavior.
- `bfe2b65c395d67cb18fc664cc09d0b355a97c4d8` — refresh AI triage documentation.


## Priority 2 follow-up — Android incoming organization-offer inbox (2026-12-31)

- [x] Extended the authenticated unit-device dispatch feed with a separate bounded pending-offer page scoped to the enrolled device's active organization and an independent monotonic `after_offer_id` cursor.
- [x] Android WorkManager now stores pending offers separately from confirmed assignments in the existing Keystore-backed encrypted state, deduplicates offer IDs and posts informational notifications when OS notifications are permitted.
- [x] Android in-app inbox displays incoming organization offers with incident details and an explicit human decision requirement.
- [x] Notification taps open the Android dispatch inbox for both confirmed assignments and pending offers.
- [x] Preserved the authorization boundary: device bearer credentials cannot accept/reject organization-level offers. The existing decision endpoint still requires an authenticated OWNER/ADMIN/DISPATCHER membership; field-device UI directs the human operator to the authorized Network portal.
- [ ] Android SDK build, pending-offer feed acceptance and physical-device behavior remain unverified; no build/tests/QA were run.
- [x] Updated Android and Network API documentation. No production resource, merge or deployment was changed.

Commits:
- `24e9b112e24346e8f1b9f15b7474e9eb96c82109` — expose organization pending offers to enrolled field devices.
- `aa222a786051193895f953ba35721dc767ec2992` — sync pending offers into Android inbox.
- `7f3142cab753a2b1d8202a9b8f7221702f7a6a7e` — show incoming offers in Android inbox.
- `90fab088b00cd350eb4629498d0a41932ff06e27` — fix offer inbox line breaks.
- `916c9d45a97c5504841faf123581fbd6ea51674f` — deep-link alerts into the inbox.
- `1d470a820d9d7d4d50e77601247918d874686dba` — open inbox from notifications.
- `89535d1e4ab52bd1ad921fcb81e9dd330a212a86` — document Android pending-offer inbox.
- `2e66f1e0b6a78b7be1980e2c63e19748d41981df` — document pending-offer device feed.


## Android offer-state reconciliation follow-up (2026-12-31)

- [x] Device dispatch feed now includes a bounded latest-100 organization offer status snapshot in addition to incremental pending offers.
- [x] Android encrypted inbox reconciles cached offer status, response note, confirmation time and assigned unit from the status snapshot, so operator decisions made in the Network portal are reflected on the field device.
- [x] Reconciliation also allows a retried existing offer ID to return to PENDING in the local view without granting the device any decision authority.
- [x] Updated Android and Network API documentation.
- [ ] Human mobile sign-in and native accept/reject controls remain unimplemented; pending offer decisions continue to require OWNER/ADMIN/DISPATCHER membership through the existing authorized portal.
- [ ] Android build and physical-device acceptance remain unverified. No build, tests, lint, QA or security scan was run.

Commits:
- `96f6a3648095b1fe8492169cd9cd48ab219cd2ff` — expose recent offer status updates.
- `61c4a3a3695ca58721ab83f0b26209e01ecd5691` — refresh Android cached offer status.
- `315f61c0f54c7e0e27bbe1a0ebedf1bc716f6322` — display updated offer decisions in inbox.
- `118e7e70203c9b3e1280bbd70a3b44833b40a4ee` — document Android status reconciliation.
- `401f1a762b88cf9a44b2c2a00147518e00407137` — document device offer status API.


## Priority 1 follow-up — triage owner filter (2026-12-31)

- [x] Added server-side triage owner filtering using the latest ownership audit event, including explicit unassigned incidents.
- [x] Only currently active administrator accounts appear as selectable owners; invalid/stale owner IDs do not widen access or create cross-organization visibility.
- [x] Filter state is preserved across queue pagination; ownership changes remain available through the existing administrator handoff endpoint.
- [x] Updated AI incident-intelligence documentation.
- [ ] Dispatcher membership-based triage queue access remains separate future work; current queue is restricted to global administrators because the underlying incident register is global rather than organization-scoped.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run.

Commits:
- `57e1bea081bb0782d21266787cd156d0319752c4` — add server-side triage ownership filtering.
- `c6573c3af0df20fbb4b0cbf29aef0e0cfa3b0f20` — add owner filter UI.
- `b5d6e49668aca53ec34c877f8830c06bde0ca4cc` — document owner filtering.


## Follow-up hardening — triage owner filter and device offer status normalization (2026-12-31)

- [x] Normalized device pending-offer incident lifecycle matching case-insensitively, so closed/resolved/cancelled incidents are not returned due to casing differences.
- [x] Normalized invalid triage owner filter values and retained active-administrator-only selection.
- [x] Parsed the changed triage owner filter and pagination Jinja fragments; no `{#` collisions found.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run.

Commits:
- `7efcdaf3c87d1776eacfdf0a7667a6fef99087b2` — normalize device offer lifecycle filter.
- `513e430075beb595fb54226840c3732e69d1d0d5` — normalize triage owner filter.

## Follow-up correction — triage owner final-field matching (2026-12-31)

- [x] Fixed administrator owner filtering for compact audit JSON where `assigned_user_id` is the final property: both comma-terminated and closing-brace values now match.
- [x] The latest ownership event remains authoritative, preserving later unassignment/reassignment behavior.
- [x] Documented the serialization edge case and its correction.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run; implementation is source-updated and awaits the separate acceptance phase.

Commits:
- `4ecbcc292d7e8b6e4cc250cd826785321a198d39` — fix final-field triage owner filtering.

## Native human dispatcher session API — initial backend implementation (2026-12-31)

- [x] Added a native mobile sign-in endpoint using the existing account password verifier and signed Flask session; returns a CSRF token and marks responses no-store.
- [x] Added authenticated session-status and logout endpoints.
- [x] Rejected administrator password-only mobile sign-in so this route cannot bypass the existing TOTP/recovery MFA flow.
- [x] Kept dispatch decision authorization on the existing OWNER/ADMIN/DISPATCHER membership path; device bearer credentials are not accepted as human identity.
- [x] Wired the existing password verifier and CSRF token generator into the Network blueprint; documented cookie/CSRF handling and security boundaries.
- [ ] Android native sign-in UI, encrypted session persistence and accept/reject controls still need integration.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. Source implementation is not operationally verified.

Commits:
- `6a8488b78f0f7ce25388f4f3f8da920a41e7f281` — add native human session API.
- `a471c5f9f3d8baba938a767f4a7707fe36c2e3d1` — register session routes after limiter setup.
- `ac0d9a202b9a6b7feae490bd76e3d47217d67956` — wire password and CSRF dependencies.

## Android human dispatch session and offer workflow (2026-12-31)

- [x] Added native human sign-in against the dedicated mobile session API; the password is cleared from the input after successful sign-in and is not persisted.
- [x] Stores the signed Flask session cookie and CSRF token inside the existing Android Keystore-backed AES-GCM state file, separate from the device bearer token.
- [x] Added separate human-session sign-out and included human credentials in the full credential-erasure path.
- [x] Added organization offer retrieval for ACTIVE organizations where the current member is ACTIVE and has OWNER, ADMIN or DISPATCHER role.
- [x] Added native ACCEPT/REJECT controls that send the human cookie and CSRF header to the existing membership-authorized decision endpoint; the UI explicitly states that administrator confirmation is still required.
- [ ] Android SDK build and runtime acceptance remain pending. Session expiry, CSRF, offline and physical-device behavior are not yet verified.
- [ ] No tests, builds, lint, QA or security scans were run.

Commits:
- `90631454c5f38a18d29f3b72806755a561374484` — add encrypted native human sign-in.
- `8bafe2e266538c5c811137af275dcfddea9f60f1` — add native offer accept/reject controls.

## Android responder availability controls (2026-12-31)

- [x] Added human-session-based response-unit listing across active organization memberships.
- [x] Added native availability controls for AVAILABLE and OFFLINE; MAINTENANCE is only offered to OWNER/ADMIN/DISPATCHER.
- [x] Availability mutations use the existing CSRF-protected human API and preserve server-side membership, organization, BUSY-state and fresh-GPS enforcement.
- [x] Updated the field-device client contract.
- [ ] Android SDK build and physical-device acceptance remain pending. No build/tests/QA were run.

Commits:
- `6d61c051d5e2f481b41172d0caff148476be7332` — add human-authorized response-unit availability controls.

## Mobile human session expiry hardening (2026-12-31)

- [x] Added a server-enforced one-hour lifetime for native human sessions, aligned with the default Flask-WTF CSRF token lifetime.
- [x] Expired mobile sessions are cleared and rejected by the Network blueprint with HTTP 401; fresh password sign-in is required.
- [x] Documented that the longer-lived signed cookie does not extend the one-hour authorization window.
- [ ] Expiry and CSRF behavior still require runtime acceptance; no tests/builds/QA were run.

Commits:
- `be742532f388d9327b00970ba554502bdacb1119` — bound native human sessions to one hour.

## Android encrypted human-session validation (2026-12-31)

- [x] Extended the Keystore-backed state validator to enforce bounded cookie/CSRF/account metadata and reject malformed or partially populated human-session state.
- [x] Existing device token and telemetry queue validation remains in place; human session fields are separate and backward-compatible when absent.
- [x] Documented the validation behavior.
- [ ] No Android build or runtime validation was performed.

Commits:
- `99f0fadf4a6b4f4be0ba283c8d455a05cf925f78` — add encrypted human session validation.
- `e7777e1371e2633f91851806a4fc5c853d46c88d` — correct validation character checks.
- `0ee5f6c8cb89f04ebbcc153b0dc80e948695c732` — correct Kotlin character literals.

## Android offline human decision retry (2026-12-31)

- [x] Human ACCEPT/REJECT decisions are persisted in a bounded encrypted queue before network submission.
- [x] Network failure and expired-session responses preserve the exact decision and note for later retry.
- [x] Added an operator-triggered retry action; exact retries rely on the existing server idempotency behavior.
- [x] Conflicting queued decisions for the same offer are rejected locally; server 409 conflicts remain queued for operator reconciliation.
- [x] Added encrypted queue validation, 50-item bound and documentation.
- [ ] Offline retry, server idempotency and Android lifecycle still require runtime/device acceptance. No build/tests/QA were run.

Commits:
- `e249fd5f4edc2b805d4fa1b935b8a11642befc52` — add bounded human decision queue validation.
- `75a7c6f58ccb2f37dbee7750b60218366a15b58c` — persist and retry offline human dispatch decisions.
- `02a71c22949067e4bdddf74ac00571c5bb0791ce` — correct Kotlin decision-queue character checks.

## Offline human decision account binding (2026-12-31)

- [x] Each queued human decision now stores the originating account ID and the encrypted-state validator requires a valid positive user ID.
- [x] Retry and submission paths verify the current signed-in account matches the decision's originating account.
- [x] A different local account cannot overwrite or retry another user's pending decision.
- [x] Documented the account-binding behavior.
- [ ] Runtime and account-switch acceptance remain pending; no tests/builds/QA were run.

Commits:
- `bd9b8afddebec338c6e02c2bbb0d78918ff481f8` — bind offline decisions to account identity.
- `2aab25df0319ea7bc70082026ede6735468e216f` — enforce original account on submit/retry.

## Offline decision note compatibility (2026-12-31)

- [x] Kept the encrypted retry queue's 1,000-character note bound while allowing normal multiline response notes supported by the API.
- [x] Documented the note behavior.
- [ ] Runtime acceptance remains pending.

Commits:
- `2c58fdb789eeb10a9ed7b7759c01a8a0f7cd0cb8` — allow multiline decision notes.

## Infrastructure review checkpoint — 2026-12-31

- Reconciled the Supabase RLS gap analysis with the current repository: migration 006 already reasserts the escalation function search_path and verifies the catalog setting. It remains unapplied to the populated Supabase project; the Security Advisor finding is not considered resolved until an authorized migration and live verification occur.
- The Vercel Hobby + Supabase Free constraint does not provide a native full PostgreSQL export runner, independent off-site backup destination, managed KMS, or isolated restore environment. The GCP Cloud Run/GCS/KMS templates are not part of the approved Vercel/Supabase-only runtime and must not be provisioned or represented as operational. Do not replace this gap with developer-PC jobs or same-project-only copies and do not claim disaster recovery is complete.
- Next source work is the safe, staged design of a non-BYPASSRLS application database role and transaction-local identity context for the Flask BIGINT session IDs. Do not add tenant RLS policies until the context is consistently applied to every relevant connection path and the runtime database role is verified; do not apply migrations to the populated project without approval.

### RLS identity-context implementation checkpoint

- Added transaction-local `rescueiq.user_id` propagation from the signed Flask session to both the main and auxiliary PostgreSQL connection adapters. Values are bounded to positive signed BIGINT IDs; unauthenticated/background connections receive an empty context, and explicit adapter commits re-establish context for the next transaction.
- This is a prerequisite only, not tenant isolation. No RLS policies or database roles were changed. The exact Vercel login role remains unverified; tenant policies stay blocked until a non-superuser, NOBYPASSRLS role and every DB access path are verified.
- No tests, builds, lint, QA, security scans, live migrations, merge, or deployment were performed.


## Evidence-backed incident review hardening — 2026-12-31

- [x] The review API now requires a non-empty evidence-based operator note when an administrator changes an incident to SUSPECTED or CONFIRMED; UNVERIFIED remains available without a note.
- [x] The same validation is enforced server-side and in the existing desktop review interaction. The existing audit event continues to preserve the previous/new state, operator note and human decision source.
- [x] Updated AI incident-intelligence documentation to clarify that human confirmation is not AI calibration and automated indicators never make fraud/authenticity decisions.
- [ ] Priority 1 still requires representative human-labelled category data, confidence calibration, stronger geospatial consistency evidence and later acceptance. No tests, builds, lint, QA, security scans or runtime checks were run.

Commits:
- `0c3bec02fb99f17e7e45f344bbc27aa428041c91` — require evidence note for suspected/confirmed decisions.
- `c5dd361a93010fc2be47d18e710c52f5d3e9c7c6` — mirror review-note validation in the desktop interaction.


## Human-labelled incident calibration data capture — 2026-12-31

- [x] CONFIRMED review decisions now require a deliberate human-reviewed category selection in addition to the evidence-based operator note. The browser does not preselect the existing dispatch category as ground truth.
- [x] The review audit record captures the verified category and reviewing administrator ID alongside the state transition and note.
- [x] Added administrator-only `/admin/triage/calibration.csv`, exporting only the latest confirmed human labels with recorded AI category/confidence, UTC review timestamp, keyed pseudonymous reviewer ID and label provenance. Reporter PII, incident description and location are excluded.
- [x] The CSV columns align with the existing calibration evaluator's required provenance fields; the export does not claim representativeness or calibration.
- [ ] Priority 1 still requires a representative, quality-reviewed labelled dataset and offline calibration/acceptance. No tests, builds, lint, QA, security scans or runtime checks were run.

Commits:
- `bec25da549b5fab577f5fc6b8c1043e68a35429c` — capture verified category and add calibration export.
- `f53fa133ae0637e7cfa595262ed9560f4e9b185b` — add category selection to the review UI.
- `f6f899b886273078c9ff3fbd65db1a87cfb398d0` — bind labels to the reviewing administrator.
- `749e771cf928af4b1ddd193bc2d1ad2b722a3aae` — require deliberate category selection.


## Calibration evidence snapshot integrity — 2026-12-31

- [x] Human review audit events now snapshot the AI category and assessment explanation at the exact time of the administrator decision.
- [x] Calibration export uses the snapshot stored in the review event, not mutable current incident AI fields; later reassessment cannot silently change historical prediction/confidence evidence.
- [x] Legacy review events without a snapshot are excluded rather than paired with potentially changed current model output.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. No merge or deployment was performed.

Commits:
- `6d28c7d61642c16e40cc5edf1db2c4f35d5858bc` — snapshot AI evidence on human review.
- `6e3e70c3d01ea1bae425bb8131c5432b6091bc7d` — document immutable calibration evidence snapshots.


## Structured calibration confidence snapshots — 2026-12-31

- [x] Review audit events now preserve the parsed category-confidence integer and confidence-method label as structured fields alongside the AI category/explanation snapshot.
- [x] Calibration CSV validates and exports these immutable structured values rather than parsing free-form text at export time; malformed and legacy records without structured snapshots fail closed.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. No merge or deployment was performed.

Commits:
- `45fff0d4d98e9cebf1f8580d38a1ba8ae2e85795` — store structured confidence evidence in review audit.
- `9b4a9d0d4479dadf9788a4b41e7ed7d9dd9b3628` — document structured calibration confidence snapshots.


## Calibration snapshot parser correction — 2026-12-31

- [x] Corrected the raw regular-expression escapes used when capturing category confidence and confidence-method metadata into the review audit snapshot.
- [x] Removed the now-unneeded free-form reason local from the CSV export path; export consumes structured snapshot fields.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. This is source inspection only; merge and deployment remain unauthorized.

Commits:
- `614151d04b1593cbf358fc6ea8c9f10796716eeb` — correct category confidence extraction pattern.
- `1507a0bfc66ad3d5160c5ecea92bffed251fe466` — correct confidence-method extraction pattern.


## Calibration export latest-event query — 2026-12-31

- [x] Moved latest-review-event selection into the database query using a correlated MAX(audit id) predicate; older review history is no longer fetched and discarded in Python.
- [x] Export semantics remain latest-decision-wins: an incident whose latest review is not CONFIRMED or lacks complete immutable AI evidence is excluded.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. No merge or deployment was performed.

Commits:
- `221276334d8cc2e721bd3c92cbd397e0cecdfc9d` — limit calibration export to latest review event per incident.
- `f862c997ffb7377dabad0c720666044acfaeffb9` — document latest-review calibration export query.


## Calibration export response protections — 2026-12-31

- [x] Added nosniff, restrictive sandbox Content-Security-Policy and no-referrer response headers to the administrator-only CSV attachment, alongside existing no-store/no-cache headers.
- [x] No templates or mobile UI were changed.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. No merge or deployment was performed.

Commits:
- `6e1de166366445d48501619e59b43abab4985255` — harden calibration CSV download response headers.
- `f9b5031da31b948e3c5e59b24cfc4ecaec3d6542` — document calibration export response protections.


## Android human MFA and dispatch authentication — 2026-12-31

- [x] Extended the native human-session login contract so accounts with TOTP enabled receive a short-lived, signed MFA-pending session instead of a password-only authenticated session.
- [x] Added a rate-limited mobile MFA challenge accepting either a six-digit TOTP or a one-time recovery code. TOTP use advances the stored counter conditionally to reject replay; recovery-code verification consumes the matching hashed code through the existing single-use recovery path.
- [x] Kept administrator MFA enforcement intact: when administrator MFA is required, an admin without an enrolled factor is directed to the established web enrollment flow and cannot receive a password-only mobile session.
- [x] Wired the existing TOTP decryption/verifier and recovery-code consumer into the Network blueprint without duplicating MFA cryptography.
- [x] Added Android authenticator/recovery-code UI, encrypted pending-cookie storage, MFA completion and secure session replacement. Device bearer credentials remain separate from the human session.
- [x] Hardened encrypted-state validation for pending MFA cookies and clear pending MFA state during full sign-out.
- [x] Updated field-device and API documentation; human accept/reject decisions continue to use the existing authenticated membership and CSRF-protected server endpoints.
- [ ] Android SDK build, backend runtime tests, TOTP/recovery integration tests, session expiry and physical-device acceptance remain pending. No tests, builds, lint, QA or security scans were run under the current instruction. No deployment or merge was performed.

Commits:
- `3b9b96b892f4bb1a5b2b846580414a1de233c82e` — add mobile TOTP and recovery-code challenge.
- `357bc4e61e7de94df0f17db12dfef5e3e910c980` — wire the existing MFA verifier into the Network blueprint.
- `28e2eb91f1685d1365d2e3be1e5494221fe0b615` — add Android MFA sign-in UI and challenge submission.
- `9b397ff9198ccc8c3e3d2cc9da52034d0a136f5f` — validate encrypted pending MFA cookies.
- `03999a3030dbabe6b1cc490f6376a010140a5a8b` — clear pending MFA state on full sign-out.
- `fa7e734403ebc4c7d9fd2bd1b07f1c79d7cc3a6d` — document mobile MFA and recovery flow.
- `3739b30ab192568b30b29f37f3c0cc1a004e817a` — update field-device README for MFA dispatch decisions.
- `f375022f1ea7e988b91affe89f1a9059a8c667dd` — clarify Android MFA implementation status.


## AI evaluation diagnostics and mobile MFA integration refinement — 2026-12-31

- [x] The offline incident-confidence evaluator now reports per-category support, predicted count, precision and recall, plus a true-vs-predicted confusion matrix. This complements accuracy, Brier score and ECE without changing runtime model confidence.
- [x] Updated the evaluation methodology document to explain the new class-level diagnostics and zero-denominator interpretation.
- [x] The Android MFA challenge response now includes the configured Flask session-cookie name so deployments with a non-default cookie name can complete the challenge.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. No merge or deployment was performed.

Commits:
- `4367693b97128f6d5c21bacb6973c48b0f9959b6` — add per-category precision, recall and confusion matrix.
- `17f5185e7467fe45ea8e45b9fa266e11d17167ed` — document expanded AI evaluation metrics.
- `733689ce2a264ad53176fe35e4136eba1fbf5a89` — return configured cookie name for Android MFA.


## Supabase RLS access preflight — 2026-12-31

- [x] Re-inspected PR #53, current feature-branch head, RLS gap analysis and migrations 003/005/006. PR remains OPEN, DRAFT and UNMERGED.
- [x] Added `scripts/audit_supabase_rls.sql`, a read-only PostgreSQL preflight that inventories the actual login/effective role, superuser/BYPASSRLS flags, transitive inherited roles, transaction-local identity context, search_path, public-table RLS/FORCE RLS state, effective table/sequence privileges, policies and application-function search_path settings.
- [x] Updated the RLS gap analysis with the exact read-only invocation and evidence-handling boundaries.
- [x] Expanded the inherited-role inventory to include transitive memberships, not only direct grants.
- [ ] The preflight has not been executed. The exact Vercel login role remains unverified because the secret must not be exposed and no approved production read-only session was supplied.
- [ ] Organization-aware tenant policies, a dedicated NOBYPASSRLS runtime role, role-to-login membership and isolated multi-tenant acceptance remain pending. No migration was applied and no live grants/policies/roles/data were changed.
- [ ] No tests, builds, lint, QA or security scans were run. No merge or deployment was performed.

Commits:
- `363e1fc348bf4ec86ff18fb046cd15bf05760895` — add read-only Supabase RLS preflight.
- `6afbaf603a1b9af1e348a52ee633247e94598f54` — document RLS preflight.
- `9737626789739ad8fdc9bae31b8a99a6ff38c4dc` — include transitive role memberships.


## Cloud-only evidence rescan orchestration — 2026-12-31

- [x] Added a dedicated-secret-authenticated `POST /api/cron/evidence-rescan` Vercel endpoint. It processes at most one due evidence record per invocation, returns retryable errors for unavailable scanning/conflicting claims, and updates the evidence-rescan heartbeat only after a completed/no-work cycle.
- [x] Reused the existing claim-fenced `rescan_one` implementation: exact object byte-length/SHA-256 verification, authenticated cloud scan, CLEAN-only promotion, quarantine handling and audit events remain centralized.
- [x] Added `scripts/**` to the Vercel Function bundle so the shared rescan module is available to the endpoint.
- [x] Added PostgreSQL migration 007 to schedule the endpoint once per minute through Supabase Cron/pg_net, retrieving the endpoint URL and dedicated secret from Vault at execution time. The migration refuses to schedule without valid Vault prerequisites and does not embed secret material.
- [x] Documented the new Vercel environment contract, Supabase Vault entry names, bounded throughput, monitoring and deployment prerequisites.
- [ ] Migration 007 is not applied. Vault entries and Vercel environment variables are not provisioned; no deployment, cloud scanner provisioning or scan execution occurred.
- [ ] A privacy-approved cloud scanner endpoint/token and signature-freshness acceptance remain external prerequisites. Throughput and runtime behavior have not been measured.
- [ ] No tests, builds, lint, QA or security scans were run. No merge or deployment was performed.

Commits:
- `cdc518538f4737ce6d970ce8da8d3a295c22f204` — add authenticated one-object evidence rescan endpoint.
- `f46b6adff386fecbe2d0a36cd87e9b0d3341fc82` — include worker package in Vercel bundle.
- `806f39cbd2d20d835dea627500f7ee4c4dd9db7e` — add Supabase Cron migration 007.
- `c18aeca2bdbe6eac0f8b5ba84c4b2d5bfccfa1a0` — document cloud-only scheduler path.
- `b2bc3c00a88af0f2cc283c15372d9c333d697007` — document evidence cron variables.
- `540b3a1bc4fddf27d400ba8d2c9ffb8a10c48415` — record cloud scheduler source status.
- `d2859fd7b023a0efb4d718d8bbf15c04acf11394` — clarify shared worker execution model.


## Cloud SLA escalation scheduling — 2026-12-31

- [x] Added migration 008 to schedule the existing authenticated Vercel `/api/cron/escalations` endpoint every minute through Supabase Cron/pg_net.
- [x] The route invokes the existing idempotent `process_escalations()` workflow, which includes critical incident escalation plus configured review/response SLA events and administrator notifications. It persists the escalation heartbeat only after successful processing.
- [x] The migration reads the exact endpoint URL and dedicated cron secret from Supabase Vault at execution time; the secret is not embedded in SQL or the pg_cron command.
- [x] Documented the Vault names and required matching Vercel secret in the AI/SLA and cloud environment documentation.
- [ ] Migration 008 is not applied. Vault values are not provisioned; endpoint deployment and schedule execution remain pending. Existing DB-side critical escalation cron remains unchanged.
- [ ] SLA notification delivery and real schedule cadence have not been verified. No tests/builds/lint/QA/security scans were run; no merge or deployment was performed.

Commits:
- `c50da689ff4eb607cfb4d4c7952571fff3ef6d45` — add Supabase Cron migration 008.
- `2389e1906c8fa20a568b5fe711e5fa9ac8e7338b` — document cloud SLA scheduler in AI/SLA notes.
- `9e4fe74519c0e6b55efe47d6d8eb5de927b262dd` — document Vault prerequisites.
- `99e94dda7f80ce947632f214ddea9b74b48228a6` — record cloud SLA scheduler status.


## Cloud escalation trigger secret-strength alignment — 2026-12-31

- [x] The authenticated Vercel escalation endpoint now requires the configured `RESCUEIQ_CRON_SECRET` (or `CRON_SECRET` fallback) to be at least 32 characters before accepting scheduler requests, matching migration 008's Vault validation.
- [x] Documented the configuration requirement and 503 behavior for missing/undersized secrets.
- [ ] Existing Vercel/Vault secret values remain uninspected and unchanged; migration 008 remains unapplied. No tests, builds, lint, QA, security scans or runtime checks were run. No merge or deployment was performed.

Commits:
- `8cceae9b75e8dfd1ec0aaa2fcbd3380dd9acfd2d` — require high-entropy secret for cloud escalation trigger.


- [x] Corrected secret selection so an empty `RESCUEIQ_CRON_SECRET` falls back to `CRON_SECRET`; a non-empty primary value remains authoritative and must meet the 32-character minimum.
- [ ] No tests/builds/lint/QA/security scans or runtime checks were run; no migration, merge or deployment was performed.

Commits:
- `56a255df9fbc84267bb6f3c66595ba893f0afeb3` — honor fallback cron secret when primary is blank.
- `c08ca5e3f65d2c1a4a06a0e0112dc9d766f44655` — clarify escalation cron secret fallback behavior.


## National Emergency Network migration privilege scope — 2026-12-31

- [x] Replaced migration 003's schema-wide `GRANT ... ON ALL SEQUENCES` with explicit per-table identity-sequence grants for the twelve Network tables only.
- [x] Explicitly revoked `anon` and `authenticated` access to those Network sequences; unrelated existing RescueIQ sequences are no longer affected by this migration.
- [x] Documented that the migration remains backend-only and does not provide tenant-aware RLS.
- [ ] Migration 003 remains unapplied. No live database roles, grants, policies, schemas or data were changed. No tests, builds, lint, QA, security scans or runtime checks were run.

Commits:
- `692f2ab0953e781df1994beb3cd989eb3a77707b` — scope Network migration sequence grants.
- `36eb47bb35ecbf7cae2ebf5b7181402c9f81b9fd` — document least-privilege Network sequence grants.

- [x] Corrected the new PL/pgSQL sequence-grant block terminator during source inspection before any execution.
- [ ] SQL syntax has not been executed or tested; migration remains unapplied and no live database changes were made.

Commits:
- `d7ac75d25b9af1c4a654ff108676494738779166` — fix Network sequence grant block terminator.
- `d40953b19f774d9d0ca8098f192d17a98055c16b` — record migration SQL source correction.


## Cloud scheduler URL validation hardening — 2026-12-31

- [x] Hardened migrations 007 and 008 to accept only HTTPS hostname-based URLs with the exact evidence-rescan or escalation endpoint path; userinfo, query/fragment-like authority text and arbitrary authority strings are rejected.
- [x] Documented the stricter validation. Standard Vercel HTTPS hostnames remain supported.
- [ ] Vault values remain uninspected/unchanged and migrations remain unapplied. No tests, builds, lint, QA, security scans, runtime checks, merge or deployment were performed.

Commits:
- `db75e4722db1a77033cba4a0cd1fb188413def09` — restrict evidence cron URL to HTTPS hostname.
- `a253604ffb4718669ed172b5200c59f42ba21297` — restrict escalation cron URL to HTTPS hostname.
- `8e41b217c2e7d8d6db19fcc03b4cfca850065df6` — document strict scheduler URL validation.


## Escalation trigger method restriction — 2026-12-31

- [x] Restricted the authenticated Flask `/api/cron/escalations` route to POST only, matching the configured Supabase pg_net scheduler and removing an unnecessary GET-trigger surface.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. No migration, deployment or merge was performed.

Commit:
- `02d3f0ad18bc726fc1d38a81a620f4436b1109b6` — restrict SLA escalation trigger to POST.


## Cloud scheduler heartbeat health endpoint — 2026-12-31

- [x] Added `GET /health/schedulers` to report minimal evidence-rescan and SLA-escalation heartbeat health without exposing timestamps or secret material.
- [x] Added a bounded configurable stale threshold (`RESCUEIQ_SCHEDULER_STALE_SECONDS`, default 180 seconds; range 60–86400); missing/stale heartbeats and DB/configuration errors return HTTP 503.
- [ ] This source endpoint has not been runtime-verified. Supabase migrations 007/008, Vault values and Vercel deployment remain pending; external alert delivery is not established.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. No migration, merge or deployment was performed.

Commit:
- `b0719f56d6ae4ca1308e8ae532e176425f438a48` — add cloud scheduler heartbeat health endpoint.


## Cloud scheduler migration duplicate-job hardening — 2026-12-31

- [x] Updated migrations 007 and 008 to unschedule all existing jobs matching each migration-owned job name before creating the replacement schedule, preventing duplicate same-name invocations on rerun or after historical duplication.
- [ ] Migrations remain unapplied; no live cron jobs were inspected or modified as part of this source change. No tests, builds, lint, QA, security scans or runtime checks were run.

Commits:
- `890e2e81852a36a63b35494827c763c7e55d2725` — make evidence scheduler migration remove duplicate jobs.
- `9e1ac8726ac6d125781c7c33d92c45af3ac06f30` — make escalation scheduler migration remove duplicate jobs.

## 2026-12-31 — Scheduler readiness gate

- Extended `GET /health/schedulers` so healthy status requires both recent persisted workflow heartbeats and valid runtime configuration.
- The endpoint now checks the evidence cron secret, the effective escalation cron secret (primary with documented fallback), and cloud-scanner readiness. Only booleans are exposed.
- A stale heartbeat alone is no longer the only degraded condition: missing cron authentication or missing cloud scanner configuration also returns HTTP 503.
- Added the corresponding infrastructure audit entry.
- Commits: `95f42374bf5bcde4ffd36e779a7cd98d8d1b11bc`, `b5fd18edfa5212c782811eb5ae9aed3ad6360262`.
- Not tested or deployed. No migration, secret, provider resource, merge, or production setting was changed.

### Scheduler health endpoint hardening follow-up

- Replaced the outbound cloud-scanner health probe with a local configuration-only check (HTTPS URL/hostname and minimum token length). The unauthenticated health endpoint therefore cannot be abused to generate remote scanner traffic.
- Documentation now distinguishes static configuration readiness from scanner liveness and signature freshness; those still require separate protected operational monitoring.
- Commits: `a593c05bb3464dc53ccf12f0f83c382ce58fd801`, `ff43c9bf218c61f10f64dda2d3276781a5d24cec`.
- Not tested or deployed.

## 2026-12-31 — Cloud scheduler enqueue audit ledger

- Added PostgreSQL migration 009 with a private, seven-day scheduler request ledger.
- Evidence-rescan and Flask SLA pg_cron jobs now record pg_net request IDs and enqueue timestamps after successful enqueue.
- The migration validates both Vault configurations before changing schedules, then atomically replaces every duplicate job with the exact owned name.
- Ledger does not store secrets, endpoint URLs, response bodies, or incident data. RLS enabled; public/anon/authenticated access revoked.
- A recorded request ID proves enqueue only, not HTTP delivery or workflow completion. Application heartbeats remain the completion signal.
- Migration source and audit documentation pushed. Migration not applied; no provider resources or live schedules changed.
- Commits: `15579193a0e774ea45247e92f6384cde9ad1f2b1`, `6d9b8c21435a50b4fa87e160283273b99390114f`.

## Scheduler audit migration hardening — 2026-12-31

Migration 009 now resolves the identity sequence for `cloud_scheduler_requests.id` with PostgreSQL's `pg_get_serial_sequence` and grants the service role access to that exact sequence dynamically. This avoids relying on a generated sequence name and fails migration execution clearly if the identity sequence is absent. The change is source-only; migration 009 was not applied. No tests, builds, lint, QA, security scans, merge, or deployment were performed.

Latest source commit: `bc67229757bf534c569943aa0fe93716dcba8fbd`.

## Cloud scheduler delivery diagnostics — 2026-12-31

Added `docs/CLOUD_SCHEDULER_OPERATIONS.md` with a read-only join between the scheduler enqueue ledger and Supabase's documented pg_net response store. The query intentionally excludes URLs, headers, response bodies and secrets. It distinguishes enqueue acknowledgement, retained HTTP response, application heartbeat and downstream delivery evidence, and documents the six-hour pg_net response-retention/unlogged-table limitation. Migration 009 remains unapplied; no provider operations or runtime checks were performed.

Latest documentation commit: `06303cc09b31254baabd714fcf08444c120b1df6`.

## Approved cloud boundary reconciliation — 2026-12-31

Reconciled the production architecture documents with the approved Vercel + Supabase-only runtime boundary. Cloud Run, GCS, Cloud KMS and other external-provider templates are explicitly non-target historical assets and must not be provisioned. The architecture now honestly records that a managed scanner and complete independent backup/DR pipeline are blocked within the current platform/plan; evidence remains fail-closed and no backup/DR readiness is claimed. No provider resources, secrets, database state, deployment or merge were changed.

Latest architecture/documentation commits:
- `9d84e4b5991760d791226cd3ac5bce447b04a05d`
- `d39191373b88e6ab70387bd1b669e35cf3c12b8b`

No tests, builds, lint, QA, security scans, or runtime checks were run.

## Infrastructure tracker and template boundary labels — 2026-12-31

Updated `INFRASTRUCTURE_READINESS.md` to mark managed malware scanning BLOCKED under the approved Vercel + Supabase-only boundary; local scanner assets are not production dependencies. Added prominent NON-TARGET / DO NOT PROVISION notices to the Cloud Run scanner and Cloud Run/GCS/KMS backup documentation so historical templates cannot be mistaken for approved production infrastructure.

Commits:
- `dfd6a319349a57c84f8501cc5c94a89d44adab03`
- `628e0245c0c8d70cde100600c9e9bb9683c40f87`
- `b5a581b8ad4f60d868d7a3b2a25925db917bce03`

No cloud resources, secrets, database state, tests, builds, QA, merge, or deployment were touched.

## Escalation scheduler database hot-path indexes — 2026-12-31

Added PostgreSQL migration `010_escalation_scheduler_indexes.sql` with:
- A partial index for un-escalated Critical/Pending incident due-time scans.
- A composite `(incident_id, event_type)` index for escalation/SLA idempotency lookups.

Documented both indexes and the migration-window consideration in `docs/CLOUD_SCHEDULER_OPERATIONS.md`. Migration 010 is source-only and has not been applied to the populated Supabase project. No tests, builds, lint, QA, security scans, database changes, merge or deployment were performed.

Commits:
- `9488cb15606567f26bf06a8b14bc6cdeb270453e`
- `5e581ab0499424ed1c067ede290e1fb77115e266`

The Critical/Pending scheduler index predicate was further narrowed to match the worker's exact unassigned condition (NULL or whitespace-only `assigned_to`), so already-assigned incidents are excluded from the partial index. The operational documentation now records this exact predicate. This is a source-only refinement; no database index was built or migration applied.

Commits:
- `c0bff0fcd6d379039cd28121d200ca95168b586a`
- `f762841f25974a07474194f3d5eb51ce37261139`


## 2026-12-31 — Incident review signal completeness

- [x] Corrected the bounded recent-incident scan so finding a possible duplicate no longer stops evaluation of independent repeated-submission and location/GPS mismatch indicators.
- [x] Retained the first matching duplicate as the displayed reference while continuing the scan for other review signals.
- [ ] No tests, builds, lint, QA, security scans or runtime checks were run. No merge, migration or deployment was performed.

Commits:
- `70dec784bb8c75eae249c17ab4fd993045532a65` — preserve independent incident risk indicators after duplicate match.
- Updated `docs/AI_INCIDENT_INTELLIGENCE.md` to document complete risk-indicator evaluation.


## 2026-12-31 — Bounded SLA escalation scan

- [x] Replaced the unbounded active-incident SLA scan with a 250-incident batch per scheduler invocation.
- [x] Added a persistent rotating incident-ID cursor in the existing `app_settings` table; it advances with each batch and wraps at the end so later incidents are not permanently starved by the oldest page.
- [x] Kept the existing escalation-history idempotency and administrator notification path unchanged.
- [ ] The 250-row batch size, scheduler cadence and end-to-end notification latency have not been load-tested or runtime-verified. No tests, builds, lint, QA or security scans were run. No migration, merge or deployment was performed.

Commits:
- `adc979b1b5be3fd98c7647a9e467eb8722a850a8` — bound and rotate SLA escalation incident scans.
- `546a6e6d464551f54d077b7e58a994e227413caa` — document bounded SLA scan behavior.

## AI incident intelligence — labelled dataset acceptance gates (2026-12-31)

- [x] Extended the calibration evaluator with optional minimum total sample, minimum per-observed-category support, and required-category coverage gates.
- [x] Dataset acceptance now reports NOT MET and exits non-zero when a configured gate fails; without explicit thresholds it clearly reports NOT ASSESSED instead of implying representativeness.
- [x] Kept thresholds operator-configurable; no arbitrary universal sample-size claim or fabricated labels were introduced.
- [ ] A representative, quality-reviewed human-labelled dataset is still required. No calibration evaluation, tests, builds, lint, QA or security scans were run.
- [ ] Model calibration and operational suitability remain unverified; confidence must not be used for dispatch or report rejection.

Commit:
- `0f684dd60bfc1127cef414a3639e1d5681d1664c` — add labelled dataset acceptance gates to AI calibration evaluator.
- [x] Extended the calibration evaluator with optional minimum distinct pseudonymous reviewer and minimum review-date-span gates; both require provenance validation and fail the acceptance gate when unmet.

Commit:
- `9eb70097d791a5286eccc201aeb17e6d60f4c9da` — add reviewer diversity and time-span gates to AI calibration acceptance.
## Shared database identity context — 2026-12-31

- [x] Centralized validation and transaction-local application of the Flask-session BIGINT identity in `rescueiq_db.apply_request_identity`.
- [x] Updated both the primary Flask PostgreSQL adapter and the auxiliary pooled adapter to call the same helper on connection entry and after explicit commit.
- [x] This reduces identity-validation drift between the two reviewed pooled access paths. It does not establish that the live Vercel login role is NOBYPASSRLS, and it does not enable tenant isolation.
- [ ] Direct connection paths, background jobs and all module-specific DB access still require a complete repository-wide review; runtime multi-tenant acceptance remains pending.
- [ ] No tests, builds, lint, QA, security scans, database changes, merge or deployment were performed.

Commits:
- `c6871c385b4290d6fe336afc333e4b651be6905e` — centralize transaction-local identity context.
- `9d06eacc3442bc6a539b2207725848f32e26d19c` — use shared helper in primary database pool.
## Calibration acceptance threshold validation — 2026-12-31

- [x] Reject NaN and positive/negative infinity for `--min-review-span-days`; non-finite floating-point thresholds can no longer silently bypass the minimum-span acceptance check.
- [x] Preserve finite non-negative operator-selected thresholds.
- [ ] No tests/builds/lint/QA/security scans or runtime checks were run.

Commit: `da1bb6c263f27a7878a580eec59693a3320a0a50`.
## Per-category reviewer diversity gate — 2026-12-31

- [x] Added optional `--min-reviewers-per-category` acceptance threshold.
- [x] The evaluator counts distinct pseudonymous reviewers independently for each true-label category and fails the configured gate when any observed category falls below the threshold.
- [x] The option requires provenance validation; no reviewer identities or labels were fabricated.
- [ ] Reviewer diversity does not prove independent adjudication or label correctness. Representative, quality-reviewed data remains required.
- [ ] No tests/builds/lint/QA/security scans or runtime checks were run.

Commit: `971994e6e9a4bc2006277cc5429d4a083f2e9182`.
## Predicted-category confidence calibration breakdown — 2026-12-31

- [x] Added per-predicted-category confidence calibration reporting to the labelled-data evaluator.
- [x] Each predicted category now reports its sample count, observed correctness, Brier score and ECE, using the same configured confidence-bin count.
- [x] This exposes category-specific overconfidence/underconfidence that can be hidden by aggregate metrics.
- [ ] Small category samples remain statistically unstable; no category-level acceptance thresholds or operational claims are inferred.
- [ ] No tests/builds/lint/QA/security scans or runtime checks were run.

Commit: `ed72f66aa12b7493217f50b35897ef6b7addffe5`.


## Phase 1 scope decision — 2026-12-31

Independent automated cloud backup, off-site replication, managed key escrow and disaster-recovery drills are deferred to a separately approved future phase. The Vercel Hobby + Supabase Free platform limitation is no longer a Phase 1 blocker or acceptance criterion. Existing backup scripts remain optional operator tooling and must not be described as an operational automated cloud DR service. No plan upgrade, paid service or new infrastructure is authorized.


## Field-device scope correction — 2026-12-31

The native Android client, Android build workflow and Android-specific documentation have been removed from Phase 1. The server-side unit/device credential, heartbeat, telemetry and dispatch-feed APIs remain platform-neutral for future authorized integrations. No Android build or physical-device acceptance is part of this phase.

## Organization invitation delivery — 2026-12-31

- [x] Connected the existing SMTP transport to organization invitations. When SMTP host/from settings are configured, invitation tokens are emailed; otherwise the API preserves the one-time private-token fallback.
- [x] Updated the desktop portal to distinguish successful email delivery from manual token sharing and hide the copy-token control after successful delivery.
- [x] Updated the Network API documentation. No SMTP credentials were changed or inspected, and no email was sent during source implementation.
