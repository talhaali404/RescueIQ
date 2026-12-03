# RescueIQ — Initial Production-Hardening Audit

Date: 2026-12-03
Branch: production-hardening
Baseline: main
Scope: Static review of app.py, requirements.txt, butterfly_engine.py, drone_rescue.py and README.md.

## Status
This is an initial static audit, not a production-readiness certification. No live deployment, penetration test, load test, or automated test suite has been executed yet. Findings are based on source inspection and require verification with tests.

## Findings

### P0 — Not ready for real emergency dispatch
The README correctly identifies this as an academic demonstration prototype. Training data, team records and response estimates are not evidence of operational readiness. Real deployment requires validated data, human dispatch authority, operational procedures, disaster recovery and approval from emergency-service stakeholders.

### P1 — Insecure fallback Flask secret key
File: app.py. The application falls back to the literal SECRET_KEY value "change-this-rescueiq-secret". If the environment variable is absent, signed sessions use a publicly known key.
Remediation: fail startup outside explicit development/test mode when SECRET_KEY is missing; use a high-entropy secret manager value and rotate any exposed key.

### P1 — Debug mode enabled
File: app.py. The direct entry point starts Flask with debug=True. Debug mode and the development server must not be exposed to untrusted networks.
Remediation: default debug off; use a production WSGI server behind HTTPS and a correctly configured reverse proxy.

### P1 — Known demo administrator created automatically
File: app.py. init_db() inserts admin@rescueiq.local with the known password RescueIQ@123 whenever the account is absent. README publishes these demo credentials.
Remediation: seed only in explicit demo mode; production admin bootstrap must use a one-time secure process and never publish production credentials.

### P1 — No CSRF protection visible in reviewed routes
Files: app.py, butterfly_engine.py, drone_rescue.py. State-changing operations use cookie-backed sessions and POST routes, but no CSRF middleware or token validation is visible in the reviewed Python files.
Remediation: add CSRF protection to browser forms and cookie-authenticated state-changing requests; define and test a deliberate strategy for JSON APIs.

### P1 — Session cookie flags not explicitly configured
File: app.py. SESSION_COOKIE_SECURE, SESSION_COOKIE_HTTPONLY and SESSION_COOKIE_SAMESITE are not explicitly configured.
Remediation: set secure cookie flags in production, enforce HTTPS, and define session lifetime.

### P1 — SQLite and in-process worker are not national-scale architecture
Files: app.py, butterfly_engine.py, drone_rescue.py. The app uses SQLite and starts a daemon escalation thread inside the web process. Multiple WSGI workers or replicas create lifecycle and duplicate-work risks; SQLite write contention and shared-file storage are constraints.
Remediation: use a managed relational database such as PostgreSQL and a separately deployed, idempotent escalation worker with distributed coordination, retries, monitoring, backups and recovery.

### P1 — Escalation worker does not start under imported WSGI app
File: app.py. start_escalation_worker() is called only in the direct script entry point. A WSGI server importing app will not start it. Starting it in every web worker instead risks duplicate processing.
Remediation: operate escalation as a separately managed worker process.

### P1 — AI category prediction is computed but discarded
File: app.py, report(). The handler calls analyze_incident(description) but discards its returned category using an underscore assignment. The user-selected form category is saved and used for dispatch. Therefore the ML category prediction is not controlling the stored category in this workflow.
Remediation: store user-reported and AI-suggested categories separately, show evidence/confidence, and require trained human confirmation before dispatch.

### P1 — Severity scoring is keyword-based
File: app.py, analyze_incident(). Severity is assigned through substring keyword matching. It does not reliably understand negation, language variation, misspellings, multiple victims or operational context. The model is not used for severity scoring.
Remediation: label this as decision support only, validate multilingual test sets, require human review and prevent low scores from suppressing urgent reports.

### P2 — Dependencies do not guarantee ML capability
File: requirements.txt. Only Flask and pytest are declared. scikit-learn is imported optionally and silently disabled if unavailable, so a normal requirements install may run without the advertised ML feature.
Remediation: decide whether ML is required; split base and ML requirements or pin a tested scikit-learn version compatible with the chosen Python version; add clean-install CI tests.

### P2 — Separate modules use fixed database paths
Files: butterfly_engine.py and drone_rescue.py. These modules create SQLite files beside source code and ignore the configurable main database path.
Remediation: centralize persistence configuration and use a managed shared database in production.

### P2 — Time handling is inconsistent
Files: app.py and drone_rescue.py. The code mixes naive UTC timestamps, local datetime.now() values and UTC strings with a Z suffix.
Remediation: use timezone-aware UTC consistently, store in UTC and convert only for display.

### P2 — Drone scan coordinates are not constrained to mission radius
File: drone_rescue.py, /api/drone/scan. Numeric conversion and mission/drone ownership are checked, but submitted scan coordinates are not checked against the mission center and radius.
Remediation: validate scan points against the mission boundary and test edge cases. Keep outputs clearly labelled simulated.

### P2 — Admin authorization needs route-wide regression tests
File: butterfly_engine.py. A blueprint before_request guard is present, which is positive. Add tests proving every page and API route rejects unauthenticated and non-admin sessions, including future routes.

## Test plan
1. Clean install on the declared supported Python version.
2. Import/startup tests with ML dependencies present and absent.
3. Authentication, registration, logout, role and session tests.
4. CSRF tests for every state-changing route.
5. Incident validation and report ownership tests.
6. Dispatch concurrency, team-state, escalation idempotency and restart tests.
7. Butterfly and drone authorization, validation and mission-boundary tests.
8. Database migration, backup/restore and concurrent-write tests.
9. Load tests with realistic request mixes and explicit service targets.
10. Deployment smoke tests behind HTTPS and a production WSGI server.

## Current verdict
Not production-ready for nationwide emergency operations. Highest-priority work: secure configuration and admin bootstrap, CSRF/session protection, separate escalation worker, database architecture, and trustworthy triage with human oversight.


## Remediation progress — 2026-12-03

Completed on `production-hardening`:
- Replaced the predictable fallback session-signing key with a cryptographically random local-development key; production now refuses startup unless `SECRET_KEY` is configured.
- Added HttpOnly, SameSite=Lax and production Secure session-cookie settings.
- Made debug mode opt-in and disabled it in production.
- Restricted automatic demo administrator creation to demo mode. Production bootstrap requires explicit admin email and a password of at least 16 characters.
- Prevented fictional sample incidents and sample response teams from being seeded when demo mode is disabled.
- Made Butterfly and Drone simulation database paths configurable through environment variables so tests and deployments can isolate their data.
- Documented production environment configuration and the requirement to use a fresh production database.
- Added an initial pytest security smoke-test suite and a GitHub Actions workflow for Python 3.10, 3.11 and 3.12.

Not yet verified:
- The GitHub Actions workflow has been committed, but no successful workflow run has been observed in this audit.
- CSRF protection is still outstanding.
- The in-process escalation thread, SQLite production architecture, operational dispatch validation, audit logging, rate limiting, monitoring and disaster recovery remain outstanding.
- No penetration, load, failover or real-world operational tests have been performed.

The changes above are a first security-hardening pass, not approval for live emergency-service use.


Additional remediation:
- Restricted `GET /api/teams` to administrators. It previously exposed response-team names, types, coordinates and availability to any signed-in user.
- Added a regression assertion for this authorization boundary.
- Replaced deprecated naive UTC generation with timezone-aware UTC internally in the main app and drone simulation. The main app temporarily preserves its existing naive-UTC database string format for compatibility.

CI verification:
- The first CI run exposed one regression: the test environment disabled demo team fixtures, causing the existing nearest-fire-team test to fail.
- The test configuration was corrected to retain demo fixtures in tests while production-mode tests still explicitly disable them.
- CI run 3 then completed successfully on Python 3.10, 3.11 and 3.12: 12 tests passed on each version.
- A new CI run (run 7) is executing against the latest authorization and timestamp changes. Its final result is pending.


Further security remediation completed:
- Added Flask-WTF CSRF protection to browser form and JSON state-changing requests.
- Added CSRF tokens to sign-in, registration, incident reporting, incident updates, incident deletion and sign-out forms.
- Added CSRF headers to Butterfly Effect and Drone Rescue JSON POST requests.
- Added CSRF tokens to dashboard delete forms that are dynamically rebuilt by JavaScript.
- Changed sign-out from GET to POST.
- Hid the published demo administrator credentials from the login page when demo mode is disabled.
- Documented the CSRF requirement in the setup notes.

Latest CI verification:
- GitHub Actions run 22 completed its test steps successfully on Python 3.10, 3.11 and 3.12.
- 13 tests passed on each Python version, including missing-CSRF rejection, authenticated admin access, citizen/admin access separation, and production refusal to start without SECRET_KEY.
- This is a security smoke-test suite, not a penetration test or performance certification.


AI category workflow correction:
- The incident form previously advertised an AI-suggested category but required a manual category selection; the report handler also discarded the model's category prediction.
- Category selection is now optional. When the citizen leaves it blank, the model/rule-based category suggestion is used as the initial dispatch category.
- Both the citizen-provided category and AI-suggested category are persisted separately (`reported_category` and `ai_category`), with additive SQLite migrations that preserve existing rows.
- Incident detail now distinguishes the dispatch category, AI suggestion and citizen-reported category.
- Added a regression test proving a blank category can be submitted and the AI category is stored.

Latest CI verification after the category workflow change:
- GitHub Actions run 28 passed its test steps on Python 3.10, 3.11 and 3.12.
- The 3.10 job log reports 14 passed. The other matrix jobs also completed successfully.


Dispatch, simulation and deployment hardening:
- Admin assignment now rejects a response team already assigned to a different active incident; reusing the current incident's team remains allowed.
- Drone scan requests now validate geographic coordinate ranges and enforce the active mission radius. Victim-distance calculations use a shared local-distance helper.
- Drone mission creation validates disaster types and title values; mission content is HTML-escaped before being rendered in the simulation UI.
- Incident map popups now escape citizen-submitted incident content to reduce stored-XSS risk.
- Main and drone SQLite connections explicitly enable foreign-key enforcement.
- Emergency reports can now be submitted with a manually entered location even when GPS permission or coordinates are unavailable. Such reports remain Pending for administrator review and are not auto-dispatched.
- Production mode now rejects demo mode, requires a production SECRET_KEY of at least 32 characters, and refuses to launch through the Flask development-server entry point.
- Added `wsgi.py` for WSGI servers and `worker.py` for the separate escalation worker. The current SQLite deployment should run one escalation worker only; this is not yet a horizontally scaled worker architecture.
- Login sessions are now marked permanent so the configured eight-hour lifetime applies.

Latest CI verification:
- GitHub Actions run 55 passed on Python 3.10, 3.11 and 3.12.
- 22 tests passed on each version, including CSRF checks, production startup guards, role boundaries, AI category persistence, duplicate team assignment prevention, drone mission-boundary validation, and GPS-optional incident reporting.


Production bootstrap and reporting usability:
- Production startup now refuses to continue if no administrator account exists, and it refuses databases that still contain the published demo administrator account.
- Production secrets are required to be at least 32 characters long; operators must still generate them with a cryptographically secure generator.
- Citizen incident reporting no longer fails solely because GPS permission is unavailable. Reports with a manually entered location can be saved as Pending for administrator review; no automatic team assignment or ETA is fabricated without coordinates.
- Added regression coverage for no-GPS reporting, production admin bootstrap, weak secrets and production server startup behavior.

Latest CI verification:
- GitHub Actions run 58 passed on Python 3.10, 3.11 and 3.12.
- 23 tests passed on each Python version.
