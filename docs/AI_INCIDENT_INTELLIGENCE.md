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
- The workflow is not yet a dedicated triage queue with assignment filtering, workload balancing, configurable SLA policy or notifications.
- No tests, builds, lint, QA, security scans or runtime checks were run as part of the development increments documented here.
