# RescueIQ — Target Production Architecture and Deployment Gate

Status: Design target only. This document does not claim the current code or infrastructure meets these requirements.

## 1. Deployment boundary

The current Flask + SQLite application is an academic single-instance prototype. Keep the existing SQLite path for local demo use. Do not point real emergency operations at this branch until the deployment gates in this document are independently verified.

A nationwide service should be deployed as a controlled, multi-environment system:

- Separate development, staging, training/demo and production environments.
- Production network isolated from public databases and administrative interfaces.
- Reverse proxy / API gateway with TLS, request size limits, rate limiting and WAF controls.
- Stateless Flask web/API instances behind a load balancer.
- Managed PostgreSQL with high availability, connection pooling, encryption, point-in-time recovery and tested restores.
- Redis or a durable queue for dispatch workflows, idempotent escalation jobs and short-lived coordination state.
- Separate worker services for escalation, notifications and integration retries.
- Centralized structured logs, metrics, traces, uptime probes and paging alerts.
- Object storage for approved evidence files, with malware scanning, encryption, access policy and retention controls.

## 2. Pakistan-wide regional model

A national service should not rely on one city-level resource table or one central dispatch assumption. Model operational coverage by agency, province, district, station and service boundary. Each participating emergency agency must own and verify its own resource roster and operational availability.

Before onboarding a district or province:
- Confirm the legally authorized agency and its operational owner.
- Verify station coordinates, service areas, unit types, shift schedules and dispatch protocols.
- Agree on incident categories, priority definitions, escalation paths and data-sharing responsibilities.
- Exercise network loss, power loss, flood/disaster surge, duplicate reports and cross-district handoff.
- Define a human dispatcher as the decision authority; the platform must not autonomously dispatch units.

## 3. Dispatch and escalation design

The current nearest-team calculation uses straight-line distance and fixed average speeds. It is a demo heuristic only.

The operational design must:
- Use verified live resource availability from agency systems or dispatcher updates.
- Use road-network routing and current closures where available; never label a straight-line estimate as an ETA.
- Validate eligibility, equipment, staffing, service boundaries and incident-type capability before presenting a team suggestion.
- Reserve a unit atomically so two incidents cannot claim it concurrently.
- Use durable queue messages with unique event IDs, retries, idempotency keys and dead-letter handling.
- Record every recommendation, human override, dispatch acknowledgement, cancellation and status change.
- Keep escalation timers durable across web restarts and worker failover.
- Display stale or missing telemetry explicitly; never treat stale availability as confirmed availability.

## 4. Security and privacy controls

Required before production:
- Threat model and independent penetration test.
- MFA for administrators and privileged dispatch roles.
- Login and registration rate limiting backed by shared Redis storage (implemented on the hardening branch); add endpoint-specific API quotas and abuse monitoring before production.
- Strong password recovery, verified email and account lifecycle controls.
- Least-privilege roles and agency/district-level tenant isolation.
- Encryption in transit and at rest; managed secret storage and key rotation.
- Audit events exported to separately controlled append-only storage.
- PII minimization, consent/legal basis, retention schedules, access logging and deletion policy.
- Security incident response plan and breach notification process.
- No real patient, victim or sensitive citizen data in academic/demo environments.

## 5. Reliability and recovery objectives

Service owners must approve measurable SLOs and recovery objectives before load testing. At minimum, define:
- Availability target and maintenance window.
- Maximum acceptable incident submission latency.
- Maximum acceptable dispatch-console refresh latency.
- Recovery Time Objective (RTO) and Recovery Point Objective (RPO).
- Queue lag and escalation processing delay.
- Maximum supported concurrent citizens and dispatch operators per region.
- Degraded-mode behavior when maps, routing, identity, database or agency integrations fail.

Test database restore, region failover, worker restart, queue redelivery, provider outage and network partition. A green CI build is not a substitute for these tests.

## 6. Deployment and rollback gate

A production release must:
1. Build an immutable artifact from a reviewed commit.
2. Install pinned dependencies into an isolated environment.
3. Run unit, integration, security and migration tests.
4. Deploy to staging and run browser/API smoke tests.
5. Apply backward-compatible database migrations with backup verification.
6. Start web and worker services under a process supervisor.
7. Pass liveness and readiness checks before traffic is shifted.
8. Monitor error rates, latency, queue lag and database health.
9. Retain the previous release and a tested rollback procedure.
10. Require an authorized release approver.

Do not stop an arbitrary process simply because it owns port 5000. Do not store production secrets in Git, build logs, screenshots or the repository.

## 7. Current repository status

Implemented on the hardening branch:
- Production secret and demo-mode guards.
- Session cookie settings, CSRF protection and database-refreshed roles on every authenticated request.
- Login and registration throttling with Redis-backed shared counters in production.
- No-store caching policy for API responses containing incident/account data.
- Separate WSGI entry point and escalation worker process.
- Optional ML dependency profile and ML-enabled CI test job.
- Append-only application audit events for incident lifecycle actions.
- Admin-only audit event API.
- Liveness/readiness probes.
- Baseline browser security response headers.
- CI test matrix for Python 3.10, 3.11 and 3.12, plus ML-enabled Python 3.12.

Still outstanding:
- Replace SQLite for multi-instance production.
- Replace single-process polling worker with durable, coordinated queue processing.
- Add privileged-user MFA, secure account recovery, verified email and API-specific abuse controls.
- Inspect and clean tracked runtime SQLite files after preserving/assessing their contents.
- Replace current Jenkins deployment process with immutable releases, service supervision, health-checked promotion and rollback.
- Add independent penetration testing, load/failover tests and operational validation with emergency-service agencies.
- Validate multilingual AI/triage behavior on representative, consented datasets; maintain human decision authority.

## 8. Go-live rule

No real emergency service should depend on RescueIQ until the responsible emergency-service authority, security reviewers and operations owners have signed off on the complete system, procedures, training, data governance and recovery tests. Until then, use synthetic data and label all maps, AI outputs, drone activity and response estimates as demonstrations.
