# RescueIQ — Production-Hardening Audit

Audit date: 2026-12-03
Branch: production-hardening
Current reviewed head: 92335fece7c7b28ff017faefd390ed20d07c9d0c
Scope: Static review of application, auth/session/CSRF configuration, DB setup, test suite, templates, CI workflow, worker/WSGI entry points and Jenkins deployment pipeline.

## Executive result

The branch already contains a meaningful first security-hardening pass. The earlier draft of this report incorrectly listed several controls as missing; those items are corrected here. The current branch has explicit production secret-key checks, secure session-cookie settings, CSRF protection, production/demo separation, a separate WSGI entry point and a standalone escalation worker.

GitHub Actions run #59 for the current reviewed head completed successfully on Python 3.10, 3.11 and 3.12. This confirms the existing automated test suite passes in those CI jobs; it is not a penetration test, load test or production-readiness certification.

## Controls verified as present

- Production refuses to start when SECRET_KEY is absent or shorter than 32 characters.
- Development gets a random ephemeral key rather than a predictable hardcoded fallback.
- Production mode refuses demo mode; secure cookie settings are configured (HttpOnly, SameSite=Lax, Secure in production) and debug mode is disabled in production.
- Flask-WTF CSRFProtect is enabled; templates include CSRF tokens and the security tests check missing-token rejection.
- Demo admin credentials and fictional seed records are restricted to demo mode. Production admin bootstrap uses environment variables, enforces a 16-character minimum password and refuses the published demo admin account in the production DB.
- Response-team API access is admin-restricted; tests cover this boundary.
- Butterfly and Drone DB paths are configurable through environment variables.
- Drone scan coordinates are checked against mission bounds; tests cover out-of-bound scans.
- WSGI entry point exists (wsgi.py) and a separate worker process exists (worker.py).
- CI workflow runs pytest across Python 3.10, 3.11 and 3.12.

## Remaining findings

### P0 — Not suitable for real emergency-service dispatch
The project README and UI identify this as an academic prototype. The classifier has only 18 short training examples across six classes. Severity is based on keyword matching. Neither model output nor priority score is validated for real emergency triage. The response teams and locations are demo records; ETA is a straight-line distance multiplier with assumed average speeds, not road-network routing or live fleet telemetry.
Required before any real use: validated multilingual and regional datasets, clinical/operational triage protocols, human dispatcher approval, real verified resource registries, road-network routing, agency integration, legal/privacy review, operational exercises and explicit service ownership.

### P1 — PostgreSQL runtime is optional; deployment cutover remains outstanding
The primary application now has an optional PostgreSQL runtime backend and a guarded SQLite-to-PostgreSQL copy utility. SQLite remains the default when RESCUEIQ_DATABASE_URL is absent. The PostgreSQL adapter has smoke coverage against PostgreSQL 16, including schema initialization, readiness, row access, rollback and generated IDs. Butterfly and Drone remain separate SQLite simulation stores.
Remediation before national scale: deploy a managed PostgreSQL HA service, configure TLS and connection pooling, verify backups/PITR and regional disaster recovery, run concurrency/load/failover tests, and execute a controlled data cutover with rollback. No production environment was migrated by this code change.

### P1 — Escalation worker is single-instance SQLite design
A standalone worker exists, which is better than relying on a web worker thread in production. However, worker.py explicitly requires exactly one process for the current SQLite deployment. Escalation state is updated in the same database and polling loop; no distributed scheduler/queue or multi-worker coordination is implemented.
Remediation: make escalation idempotent under multiple workers, add lease/locking or a durable queue, retries, dead-letter handling, metrics and alerting. Test worker crash/restart and duplicate delivery.

### P1 — Jenkins deployment pipeline is not production-safe yet
Jenkinsfile copies the working tree to a fixed Windows deployment directory, installs packages directly into the runtime Python environment, stops whatever process listens on port 5000, and triggers a preconfigured Windows scheduled task. It does not demonstrate immutable releases, a health-checked atomic switch, rollback, environment/secret provisioning, service supervision, or a production WSGI/worker lifecycle. The scheduled task's actual command and environment were not available in the repository review.
Remediation: separate CI from CD; deploy versioned release directories, pin/install dependencies in a dedicated virtual environment, use a managed Windows service or approved process supervisor for WSGI and worker, inject secrets securely, health-check before switching traffic, retain rollback and never kill an unrelated listener by port alone.

### P1 — SQLite database files are committed to the repository
The repository root contains tracked binary files butterfly_effect.db and drone_rescue.db. The current .gitignore excludes rescueiq.db but not these two database files. Their contents have not been inspected as part of this audit, so they may contain demo records or other persisted data.
Remediation: inspect the database contents and history for personal/sensitive data; preserve a backup if needed, remove runtime database artifacts from version control, add all SQLite DB/WAL/SHM patterns to .gitignore, and rotate any credentials or sensitive values if discovered. Do not assume adding .gitignore alone untracks files already committed.

### P2 — ML capability is optional but not installed by requirements
requirements.txt includes Flask, pytest and Flask-WTF, but not scikit-learn. app.py catches import errors and silently disables ML. Therefore a clean CI or local install may pass tests while using the fallback category rules rather than the advertised TF-IDF/Logistic Regression classifier.
Remediation: define separate base and ML requirements, pin tested scikit-learn and compatible numerical dependencies for supported Python versions, and run CI in both ML-enabled and fallback modes. Expose the active mode clearly in health/diagnostic output.

### P2 — Account protection still needs additional controls
Passwords are hashed. The hardening branch now limits login POSTs to 5 attempts per source IP per minute and registration POSTs to 5 per source IP per hour; production requires shared Redis storage. Authenticated requests also reload the current account role from the database so role changes and account deletion revoke existing access on the next protected request.
Still outstanding: privileged-user MFA, verified email, secure account recovery, stronger configurable password policy, account-level risk detection, API-specific quotas and abuse monitoring. Source-IP throttling can affect users behind shared NAT and is not a complete identity protection system.
Remediation: implement MFA for administrators, secure account recovery and verified email; add monitored account-level controls and endpoint-specific API limits; retain audit events for privileged actions.

### P2 — Limited auditability and operational observability
Escalation history exists, but the review did not establish a complete append-only audit trail for report edits, assignments, status changes, user/admin actions or data deletion. Centralized structured logs, metrics, traces, uptime checks and operator alerts were not verified.
Remediation: add append-only actor/action/timestamp records, correlation IDs, privacy-safe structured logging, service metrics and alerting. Define retention and access policy.

### P2 — Automated tests are useful but still narrow
Current tests cover basic startup, AI classification, distance, schema, nearest-team selection, CSRF, cookie flags, role boundaries, duplicate team assignment, drone boundary checks and production configuration. The CI matrix is green, but the suite does not yet demonstrate load capacity, concurrency under realistic contention, backup restoration, worker recovery, deployment rollback, browser workflows or security penetration coverage.
Remediation: add integration and property tests, concurrent dispatch tests, worker restart/idempotency tests, migration/restore tests, browser end-to-end tests and load tests with measurable SLOs.

## Immediate next work sequence

1. Inspect tracked SQLite databases and remove runtime DB artifacts from source control safely.
2. Make the Jenkins deployment process reproducible and rollback-capable without changing the user's live task until its configuration is understood.
3. Split ML and base dependencies; add CI coverage for both modes.
4. Add login throttling, administrator MFA design, append-only audit events and monitoring.
5. Plan the PostgreSQL migration and multi-worker escalation design.
6. Run integration, failure-recovery, security and load tests against declared targets.

## Current verdict

The hardening branch has passed its current automated CI matrix. It is materially safer than the initial prototype, but it is still not production-ready for nationwide emergency operations. Do not use it to make or automate real dispatch decisions.

## Work completed in this pass

- Added `requirements-ml.txt` as an optional installation profile so the core install remains lightweight while the advertised scikit-learn classifier can be deliberately enabled.
- Added an ML smoke test that verifies known Fire and Medical examples when the ML dependency is installed.
- Added a dedicated GitHub Actions ML-enabled job that installs the optional dependencies, asserts the classifier is active, and runs the full suite.
- Updated README setup instructions to distinguish the base keyword fallback from the optional ML classifier.
- Added ignore patterns for SQLite database files and SQLite WAL/SHM journals. Note: this does not remove the two database files already tracked in Git; those remain a pending cleanup item until their contents and history are inspected.
- Verified the existing pre-change workflow run #59 passed on Python 3.10, 3.11 and 3.12. New CI runs for the ML-enabled job and documentation/config changes are pending at the time of this update.


### CI verification update

GitHub Actions run #64 completed successfully after adding the ML-enabled job. All four jobs passed:
- Base test suite on Python 3.10
- Base test suite on Python 3.11
- Base test suite on Python 3.12
- ML-enabled full test suite on Python 3.12, including the explicit classifier-availability assertion

This confirms the optional scikit-learn installation path and current test suite work in CI. It does not validate the classifier for real-world triage.


## Additional implementation — append-only audit trail

Implemented on the hardening branch:
- Added an `audit_events` table and index through the normal schema initialization/migration path.
- Added a transaction-aware helper that records the authenticated actor, action, entity, entity ID, minimal JSON details and UTC timestamp.
- Incident creation, meaningful status/assignment changes, single-incident deletion and bulk deletion now write audit events in the same database transaction as the action.
- Incident deletion no longer erases its audit event. Escalation history retains its existing incident lifecycle behavior.
- Added an administrator-only `GET /api/audit-events` endpoint with a bounded 1–200 result limit and no-store response headers.
- Added regression tests for create/update/delete audit persistence, admin-only access and limit validation.

This is an initial application audit trail, not a tamper-proof compliance ledger. A production deployment should export events to a separately controlled append-only log service or immutable storage, define retention and access controls, and monitor audit-write failures.


## Additional implementation — health probes

- Added public `GET /health/live` for process liveness without a database dependency.
- Added public `GET /health/ready` to verify the primary database connection and required core tables.
- Both probes return minimal responses with no-store cache headers.
- Added automated tests for successful liveness/readiness responses and documented their intended use.

These are basic probes only. Production monitoring still needs external uptime checks, structured logs, metrics, alerting, dependency checks and tested recovery procedures.


## Additional implementation — browser security headers

Added baseline response headers for MIME sniffing protection, clickjacking protection, referrer handling and browser feature restrictions. HSTS is emitted only in production mode and assumes TLS is correctly terminated in front of the Flask application. Automated tests assert the baseline headers.


## Nationwide deployment architecture

Added `docs/TARGET_PRODUCTION_ARCHITECTURE.md` with the target topology, Pakistan-wide agency/region onboarding requirements, dispatch and escalation safeguards, security/privacy controls, reliability objectives, deployment/rollback gates and go-live rule. This is a design document, not deployed infrastructure or a claim of nationwide readiness.


## CI verification for recent changes

The following GitHub Actions runs were checked at the time of this audit:
- Run #71: audit trail lifecycle tests and admin-only audit API checks — all four jobs passed.
- Run #74: liveness/readiness endpoint tests — all four jobs passed.
- Run #78: baseline HTTP security-header tests — all four jobs passed.
- Run #81: adds the simulated database-outage readiness test; this run was still in progress/queued when last checked.
- Later documentation-only architecture and CI-concurrency commits have their own workflow runs pending.

A passing CI matrix means the automated tests pass in the hosted test environment. It does not establish security certification, national capacity or operational suitability.


## Additional implementation — live session permission checks

A focused authentication review found that the signed browser session cached the user's role for its full lifetime. A role change or account deletion would therefore not revoke already-issued access immediately.

Updated the shared `login_required` guard to reload the account's current identity and role from the database on every protected request. Deleted accounts now have their session cleared and are redirected to sign in; role changes take effect on the next protected request, including administrator API access. Added regression tests for immediate administrator-role revocation and deleted-account session invalidation.

This does not replace login throttling, MFA, verified account recovery, or a server-side session store. Per-request account lookup also adds a database read to protected requests and should be revisited as part of the planned PostgreSQL/Redis architecture.


## Additional implementation — authentication rate limiting

Added Flask-Limiter controls to the public authentication endpoints:
- Login POST requests are limited to 5 per source IP per minute.
- Registration POST requests are limited to 5 per source IP per hour.
- Exceeded limits return HTTP 429; rate-limit response headers are enabled.
- Local development uses in-memory storage for convenience.
- Production startup now requires a Redis-backed storage URI (redis:// or rediss://) so counters can be shared across WSGI processes and instances. The Redis client extra is included in the base requirements.
- README documents Redis setup and warns against trusting arbitrary forwarded-IP headers behind proxies.
- Added tests for login throttling and production refusal when shared Redis storage is not configured.

Operational caveats: production must provide a secured, monitored Redis service and a correctly configured trusted-proxy boundary. Source-IP limits can cause false positives when many legitimate users share a NAT address; account-oriented controls, alerting, MFA and abuse-response procedures remain necessary. The limiter is not a complete identity protection system.


## Additional implementation — bounded inputs and private API caching

- Set a 1 MiB maximum request-body size.
- Added server-side bounds for registration names, email addresses and passwords, plus basic email-format validation.
- Added login-side upper bounds for email and password values before database/password-hash work.
- Added server-side incident title, description and location limits; aligned the registration, login and incident forms with those limits.
- Added regression tests for invalid email, oversized incident title and the global request-body limit.
- All `/api/` responses now receive `Cache-Control: no-store, max-age=0`, including dashboard, incident, team and citizen-report data.
- Fixed the dashboard's initial incident-delete form so its confirmation handler is attached to the form submission rather than the hidden CSRF input.

These controls reduce oversized-input and accidental cache exposure risks. They do not replace WAF controls, endpoint-specific API quotas, content moderation or a privacy review.


## Additional implementation — Redis readiness dependency

Production readiness now checks both the primary application database and the configured Redis rate-limit store. A Redis connectivity failure returns HTTP 503 from `/health/ready`, matching the fail-closed dependency required by production login throttling. The Redis client uses bounded connect/read timeouts; it is created without an eager connection and is pinged by the readiness probe. Added a regression test for simulated Redis outage.


## PostgreSQL migration — phase 1 foundation

Added on `production-hardening`:

- Added `migrations/postgresql/001_initial_schema.sql` for the primary application tables, identity columns, foreign keys and operational indexes.
- Added the optional `requirements-postgres.txt` dependency profile using Psycopg 3.
- Added `scripts/migrate_sqlite_to_postgres.py`, a read-only-source, non-destructive copy utility. It preserves primary keys, advances identity sequences, copies tables in dependency order, verifies row counts and refuses non-empty targets.
- Added `docs/POSTGRESQL_MIGRATION.md` with backup, stop-the-writers, copy, verification and rollback guidance.
- Added PostgreSQL 16 CI service coverage for successful migration, preserved IDs and relationships, identity sequences, non-empty-target refusal and incomplete-source refusal.

**Runtime status:** the Flask application still uses SQLite. This commit does not switch the runtime or the escalation worker to PostgreSQL. The existing application contains SQLite-specific schema inspection, transaction and generated-ID behavior. A separate runtime-adapter phase, route/worker integration tests, concurrency testing and a tested rollback are required before cutover. Butterfly and Drone simulation databases remain separate SQLite stores.

The source SQLite file is never deleted or changed by the copy utility. Do not expose the platform to real emergency dispatch based on this migration foundation.


## Additional implementation — optional PostgreSQL runtime

- Added an optional Psycopg 3 connection adapter selected through `RESCUEIQ_DATABASE_URL`; SQLite remains the default for local demos.
- PostgreSQL startup applies the checked-in primary schema and uses PostgreSQL catalog queries for schema/readiness checks.
- Added compatible row access, transaction context handling, parameter binding, portable settings upserts and atomic `INSERT ... RETURNING id` for incident creation.
- Response-team selection and administrator assignment acquire PostgreSQL row locks to prevent two concurrent requests from claiming the same available team. Escalation selection uses `FOR UPDATE SKIP LOCKED` to avoid duplicate work across workers.
- Kept Butterfly and Drone as separate simulation-only SQLite stores.
- Added PostgreSQL 16 runtime tests for application startup/readiness, mapping and positional row access, rollback on exception and generated ID persistence.

The PostgreSQL path is optional and not enabled in any existing deployment automatically. A successful smoke-test suite is not proof of nationwide capacity, failover readiness or suitability for live emergency dispatch.
