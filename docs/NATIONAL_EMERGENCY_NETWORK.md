# RescueIQ National Emergency Network

Status: Active development on `feature/national-emergency-network`. This is an additive upgrade to the existing Flask application, not a replacement.

## Compatibility and safety principles

- Existing citizen accounts, incident records, AI triage, simulations, response teams, notifications, audit events, and dashboards remain in place.
- SQLite remains supported for local/demo use; PostgreSQL remains supported for shared deployments.
- Organization accounts are separate from citizen/admin account roles. Membership and organization status are checked on every network API request.
- Organization registration starts in `PENDING`. An administrator must approve it before members can register units or receive dispatch offers.
- Dispatch offers are requests for an organization to respond. Acceptance records willingness/availability only; it does not autonomously assign or dispatch a vehicle. A human dispatcher remains responsible for incident assignment.
- Vehicle GPS updates are accepted only from active organization members with an authorized operational role. Coordinates and accuracy are validated.
- Live vehicle locations are treated as fresh for two minutes; stale telemetry is not returned as live.
- Incident conversations are scoped to the incident and participating organization. Messages are limited to 4,000 characters.
- Mutating endpoints remain behind the application's existing login and CSRF protection.

## New database tables

| Table | Purpose |
|---|---|
| `organizations` | Organization identity, service area, verification and review state |
| `organization_members` | User membership and organization-level role |
| `organization_units` | Agency-owned ambulance, fire, police and rescue units |
| `dispatch_requests` | Human-issued response offers and organization decisions |
| `vehicle_location_history` | Timestamped GPS telemetry |
| `network_conversations` | Incident-scoped organization conversations |
| `network_messages` | Messages exchanged in a conversation |

Tables are created additively during the existing application initialization. Existing tables and records are not dropped or rewritten.

## API surface

### Organization onboarding and review

- `POST /api/network/organizations` — submit an organization for verification.
- `GET /api/network/organizations` — list the signed-in user's memberships.
- `GET /api/network/admin/organizations?status=PENDING` — administrator review queue.
- `POST /api/network/admin/organizations/<id>/review` — approve, reject, suspend or reactivate.

### Units and tracking

- `POST /api/network/organizations/<id>/units` — register a unit for an approved organization.
- `GET /api/network/organizations/<id>/members` — owner/admin view of organization members.
- `POST /api/network/organizations/<id>/members` — add an existing RescueIQ account with an organization role.
- `GET /api/network/organizations/<id>/units` — list the organization's units.
- `POST /api/network/units/<id>/location` — submit a validated location update.
- `GET /api/network/units/live` — administrator view of fresh, verified-organization unit telemetry.

### Dispatch and communication

- `POST /api/network/incidents/<id>/dispatch-offers` — administrator sends offers to selected approved organizations.
- `GET /api/network/dispatch-requests?organization_id=<id>` — organization reviews its offers.
- `POST /api/network/dispatch-requests/<id>/decision` — organization accepts or rejects an offer.
- `POST /api/network/incidents/<id>/conversations` — administrator opens an incident conversation with an approved organization.
- `GET|POST /api/network/conversations/<id>/messages` — read or send incident-scoped messages.

## Current limitations and next integration work

This first integrated network slice establishes the backend data model and protected API workflows. It does not yet provide:

- Organization-facing desktop portal screens or administrator verification UI.
- Secure evidence/document upload to managed object storage.
- Real-time WebSocket delivery, push notifications or voice calling.
- Road-network routing, validated ETA calculation or automatic agency-system integrations.
- Unit assignment from an accepted offer; that remains a separate human-confirmed action.
- Agency identity verification, legal onboarding or operational agreements.

Do not represent a registered organization or unit as a real emergency-service partner until independently verified. Do not use this development branch for real emergency dispatch. Production requires agency authorization, security review, data governance, monitoring, resilience and operational acceptance testing.
