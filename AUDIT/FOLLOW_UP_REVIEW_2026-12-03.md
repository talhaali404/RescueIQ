# RescueIQ — Follow-up Engineering Review

Review date: 2026-12-03
Branch: `production-hardening`
Reviewed head at start of follow-up: `6f4e8bcd1cb16d55e729cbd1d6a923992c797345`
Scope: Repository source, templates, static assets, database migration scripts, tests, GitHub Actions and Jenkins pipeline.

## Changes made in this follow-up

- Refresh the signed-in account and role from the primary database on every request, including Butterfly Effect and Drone Rescue blueprint routes. This closes the stale-role window on routes that do not use the main app's `login_required` decorator.
- Add a regression test proving that an administrator demoted to a normal user loses access to both simulation pages and APIs without signing in again.
- Expand `.gitignore` for runtime SQLite files, SQLite journals, local environment files and build outputs. Note: ignore rules do not untrack database files already committed.
- Replace the Jenkins pipeline's unsafe "kill whatever listens on port 5000" behavior. The pipeline now builds in a dedicated virtual environment, validates and tests, packages a versioned ZIP, archives it, and only deploys when explicitly opted in with an approved `RESCUEIQ_DEPLOY_SCRIPT`. It never kills an arbitrary port listener.
- Prevent overlapping CI runs from cancelling one another.
- Improve the standalone escalation worker with graceful SIGINT/SIGTERM shutdown and exponential backoff after failures.

## CI validation

A GitHub Actions run was triggered for the follow-up head. See the latest run linked from the repository Actions page. A passing result is not claimed until every job for the exact final commit has completed successfully.

## Remaining work and limitations

### Runtime database artifacts
The repository tree contains tracked `butterfly_effect.db` and `drone_rescue.db` files. Their binary contents could not be safely inspected through the available text-only repository interface. They have not been deleted or rewritten: first make a verified backup and inspect them locally for personal or operational records. The new ignore rules prevent newly-created database files from being added, but do not remove already tracked files.

### Jenkins deployment integration
The pipeline is safer, but deployment is deliberately opt-in. An administrator must provide and review a deployment script through Jenkins configuration. The actual Windows service name, process supervisor, deployment paths, TLS endpoint and secret injection mechanism are environment-specific and were not available for verification. Do not enable deployment until those details are configured and tested.

### AI and dispatch validation
The classifier still uses a small demonstration dataset (18 short examples across six categories), and severity remains keyword-based. No confidence score should be interpreted as calibrated risk. The current distance estimate is a straight-line heuristic, not a road ETA. These features must remain advisory and require trained human review.

### Worker coordination
The worker now shuts down cleanly and backs off on failures. SQLite deployments still require exactly one worker. A durable queue, leases, dead-letter handling, multi-worker stress tests and monitoring are still required for larger PostgreSQL deployments.

### Production operations
The repository does not provide a verified production environment, agency integrations, live fleet telemetry, managed backups/PITR, independent penetration testing, MFA, tested disaster recovery, or service-level monitoring. PostgreSQL support and readiness endpoints are implementation components, not proof of production readiness.

### Browser and end-to-end validation
The repository has backend tests and responsive styles, but no verified real-browser end-to-end suite covering registration, reporting, admin triage, assignment, citizen tracking, notifications, mobile navigation and simulation workflows. These still require browser automation and a staging environment.

## Safety boundary

RescueIQ remains an academic prototype. It must not be used to make real emergency triage or dispatch decisions. Real deployment requires validated local protocols, verified agencies and resources, trained human dispatchers, legal/privacy review, independent security testing and operational exercises.
