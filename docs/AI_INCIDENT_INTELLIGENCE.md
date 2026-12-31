# RescueIQ AI Incident Confidence & Report-Risk Indicators

## Scope

This is the first development increment for Priority 1 of the National Emergency Network roadmap. It adds explainable confidence and report-review signals to the existing incident intake path without replacing Gemini, the local classifier, the current severity rules, or the human operator workflow.

## Implemented

- Category confidence is derived from the fitted local classifier's predict_proba output when the local ML path is used. It is explicitly labelled an **uncalibrated model probability**; it must not be represented as a statistically calibrated probability.
- When cloud AI is selected, or the local classifier probability is unavailable, RescueIQ emits a bounded rule-based heuristic score rather than fabricating a model probability.
- Severity confidence is shown as a separate heuristic strength indicator. It is not a probability.
- Uncertain assessments are explicitly marked for additional operator confirmation.
- Explainable report-risk indicators include similar recent reports, repeated recent submissions by the same account, negated/contradictory wording, and past-event time references that require confirmation that the emergency is still active.
- A citizen-selected category that differs from the AI-suggested category creates a non-blocking review indicator so an operator can reconcile the description and category. This difference is not treated as misuse or grounds for report rejection.
- The assessment and indicator details are written to the existing incident audit event in the same transaction as incident creation.
- The incident detail view displays the confidence method, uncertainty and review indicators through the existing AI assessment explanation field.
- Recent incidents are checked for matching normalized location labels with GPS points more than 3 km apart; this is a heuristic review prompt, not geocoding or proof of a false location.
- Administrators can record SUSPECTED, UNVERIFIED or CONFIRMED through the authenticated, CSRF-protected POST /api/incidents/{id}/review endpoint. SUSPECTED requires an evidence-based note; each decision is append-only in the incident audit history.
- The desktop incident detail page exposes the three human review actions, a required note for SUSPECTED, live save feedback and the latest saved state. The existing audit history displays the recorded decision and operator note.
- The administrator command center loads the latest human verification state for recent incidents and offers a desktop-only filter for UNVERIFIED, SUSPECTED and CONFIRMED records.
- The incident register shows the current review-state badge on desktop; review metadata is hidden below the desktop breakpoint to preserve mobile layouts.

## Safety properties

- No report is rejected or labelled fake because of low confidence or a risk indicator.
- Indicators are review prompts, not fraud findings.
- Existing emergency intake, classification, severity, dispatch and incident records are preserved.
- Human administrators remain responsible for verification and dispatch decisions.
- No new database table or migration is required for this increment; assessment metadata is stored in the existing audit event and ai_reason field.
- No template or mobile layout was changed.

## Known limitations / next work

- Confidence values are not calibrated against a representative labelled dataset. Calibration and model-quality evaluation belong in the later testing/acceptance phase.
- Duplicate detection is a bounded recent-record similarity check, not a trained fraud model.
- Location and temporal checks are limited to evidence present in the submitted text and existing incident records; no external geocoding or identity-risk inference is performed. The 3 km location threshold is a heuristic and has not been evaluated against representative local address/GPS data.
- The review state is explanatory metadata, not a replacement for the incident lifecycle status.
- Administrators can assign or hand off an active incident's triage ownership to another active administrator through the CSRF-protected POST `/api/incidents/{id}/triage-assignment` endpoint and desktop incident-detail control. Assignment changes and optional handoff notes are append-only audit events; resolved incidents cannot be assigned, and the action does not change dispatch or verification state. The desktop command-center register also filters by assigned administrator or unassigned status and displays the latest owner badge. Admin analytics summarizes active assignment counts by currently active administrator and separately counts unassigned or inactive-owner incidents.
- Admin analytics includes active-incident age buckets and verification-state counts for workload visibility; these are informational elapsed-time indicators only, not response-time guarantees or automatic escalation.
- The dedicated paginated triage queue, severity-based configurable SLA targets, latest-state filtering, workload visibility and idempotent administrator notifications are now implemented in source. Runtime behavior and notification delivery remain unverified; the queue is not an auto-dispatch system.
- No tests, builds, lint, QA, security scans or runtime checks were run as part of the development increments documented here.


## Dedicated triage queue and severity-based SLA policy (2026-12-31)

- Added the administrator-only `/admin/triage` queue with database-side search by incident ID, title, category and location; filters for severity, category, lifecycle status and latest human verification; and fixed 25-row pagination.
- Added AI signal filters for uncertain predictions, uncalibrated model probabilities and rule-based heuristic assessments. These identify the confidence method/uncertainty text already stored with the assessment; they do not imply statistical calibration.
- Added stable queue ordering by priority, oldest first, newest first, and open/oldest-first SLA review order. The queue defaults to active incidents and includes resolved records only when explicitly selected.
- Latest verification and ownership metadata are loaded through correlated latest-audit lookups, so each incident appears once and old audit states do not create duplicate queue rows.
- Added administrator-only severity-based review and response deadline configuration, stored in existing `app_settings` records. Values are bounded to 1–10,080 minutes and policy changes are append-only audited.
- Queue rows calculate UTC review/response deadlines from the incident's UTC creation timestamp, mark approaching at 80% and breached after the deadline, and stop counting resolved incidents as active response work. Current policy values are applied to existing incidents as documented in the settings UI.
- Integrated approaching/breached review and response SLA events into the existing scheduled escalation worker. Each incident/event type is recorded once in `escalation_history`; only the transaction that inserts the event sends notifications to current administrators, preventing repeated scheduler runs from duplicating the same notification. A cloud-only Vercel endpoint at `/api/cron/escalations` can execute the Python workflow; migration 008 prepares a one-minute Supabase Cron/pg_net trigger using a dedicated Vault-held secret. This scheduler migration is source-prepared only and has not been applied; notification delivery remains unverified.
- New incident notifications continue through the existing administrator notification function. SLA notifications reuse the existing notifications table and scheduler; no separate notification service or provider was introduced.
- All verification decisions remain human-controlled. SLA notifications do not mark incidents fake, verify incidents, or autonomously dispatch responders.
- No tests, builds, lint, QA, security scans or runtime checks were run. Jinja parsing and delimiter checks are the only validation performed for template changes.


The dedicated queue additionally supports server-side triage-owner filtering, including the unassigned state, based on the latest append-only ownership audit event. Only currently active administrator accounts are selectable as owners. The existing administrator handoff control remains the mechanism to change ownership; the queue filter does not assign incidents automatically.


## Evidence-backed human review decisions

Administrators can keep an incident UNVERIFIED without a note, but changing its review state to SUSPECTED or CONFIRMED requires a non-empty operator note (maximum 500 characters). CONFIRMED additionally requires the operator to deliberately select a human-reviewed category; the current dispatch category is not silently accepted as the ground-truth label. The server enforces these requirements independently of the browser UI and records the note, prior/new state, verified category, operator ID and human decision source in the audit event. AI indicators never automatically classify a report as suspected or confirmed. A CONFIRMED decision means an authorized administrator has reviewed the report as genuine and selected its category; it does not turn an uncalibrated AI confidence value into a probability or replace dispatch judgment.

The administrator-only `/admin/triage/calibration.csv` export emits only the latest explicitly CONFIRMED decisions with a human-reviewed category and a recorded AI category/confidence. Reviewer IDs are keyed pseudonyms, and reporter names, descriptions, contact details and locations are excluded. The CSV includes the provenance columns required by `scripts/evaluate_incident_calibration.py --require-provenance`. This export is an auditable starting dataset, not evidence that the labels are representative or that the confidence scores are calibrated.


## Calibration evidence snapshot integrity

The human-review audit event now snapshots the AI category and full assessment explanation at the moment the administrator records the decision. The calibration CSV reads those immutable audit details rather than joining the incident's current AI fields, so a later reassessment or edit cannot silently rewrite the prediction/confidence paired with an earlier human label. Older review events without snapshots are intentionally excluded from the export instead of being paired with potentially changed current incident data.


The review audit also stores the parsed category-confidence integer and confidence-method label as separate structured snapshot fields. The CSV exporter validates and reads these fields directly; it does not need to re-parse the free-form assessment explanation. This preserves the original confidence/method pair and makes malformed or legacy records fail closed.


The calibration export query selects only the latest human-review audit event for each incident at the database level. Older review history is not fetched and then discarded in application memory; if the latest decision is no longer CONFIRMED or lacks a complete snapshot, that incident is excluded.


The administrator-only calibration CSV response is marked no-store, served as an attachment, and includes nosniff, restrictive sandbox CSP and no-referrer headers to reduce browser handling and caching exposure of the labelled dataset.


## Cloud escalation trigger authentication hardening

The Vercel `/api/cron/escalations` endpoint now rejects scheduler configuration unless the selected `RESCUEIQ_CRON_SECRET` (or fallback `CRON_SECRET`) contains at least 32 characters, matching migration 008's Vault preflight. Missing or undersized configuration returns 503 before request authentication; the endpoint continues to use constant-time comparison for supplied credentials. Existing Vercel and Vault values were not read or changed, and the migration was not applied. No tests, builds, lint, QA, security scans or runtime checks were run.

The secret selection also treats an explicitly empty `RESCUEIQ_CRON_SECRET` as unset and falls back to `CRON_SECRET`, avoiding an accidental 503 when a blank primary variable coexists with a valid legacy fallback. A non-empty primary value still takes precedence and must meet the 32-character minimum.


## Cloud scheduler request contract

The `/api/cron/escalations` endpoint accepts authenticated POST requests only. Supabase Cron/pg_net uses POST; GET requests are not a supported trigger path. The endpoint requires a configured 32-character-minimum server-side secret and continues to run the idempotent escalation workflow.


### Independent risk indicators are evaluated together

The bounded recent-incident scan continues after finding the first possible duplicate. Duplicate detection therefore no longer short-circuits the independent repeated-submission count or location/GPS mismatch check. The first matching duplicate remains the displayed reference, while all other configured indicators can still be emitted. This is a review-signal completeness correction; it does not change report acceptance, verification or dispatch decisions.


### Bounded SLA escalation scan

The Python SLA escalation worker processes at most 250 active incidents per invocation using a persistent, rotating incident-ID cursor stored in the existing `app_settings` table. The cursor advances with the batch and wraps to the beginning after the end of the active-ID range, preventing a permanently busy oldest page from starving later incidents. SLA event creation remains idempotent through `escalation_history`; the cursor is scheduling progress only and is not evidence that every incident was processed in a given invocation. With more than 250 active incidents, an incident may wait for a later scheduler cycle. This source change has not been load-tested or runtime-verified.
### Labelled dataset acceptance gates

The calibration evaluator supports optional, operator-selected minimums for total labelled records, per-category support, required category coverage, distinct pseudonymous reviewers and elapsed review-date span. Reviewer and date-span gates require provenance validation. A configured gate that is not met produces a non-zero exit status; omitting thresholds reports acceptance as NOT ASSESSED. These gates are dataset-screening controls, not proof of representativeness, reviewer independence, absence of bias or model calibration. Thresholds must be selected and justified by the dataset owner; no universal minimum is implied.
The evaluator also supports an optional `--min-reviewers-per-category` gate. It measures distinct pseudonymous reviewers for each observed true-label category, rather than relying only on the dataset-wide reviewer count. The option requires provenance validation and fails acceptance when a category falls below the configured threshold. This is a coverage signal only; it cannot establish reviewer independence, adjudication quality, or representativeness.
The offline calibration evaluator reports confidence calibration separately for each predicted incident category, including prediction count, observed accuracy, Brier score and expected calibration error. This can reveal category-specific confidence behavior masked by aggregate scores. These estimates are descriptive and may be unstable for small category samples; they do not establish calibration or dispatch suitability without representative, quality-reviewed labels and separately defined acceptance criteria.
