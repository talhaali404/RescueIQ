# Cloud Scheduler Operations — pg_cron and pg_net

**Scope:** source-level operational guidance for the cloud evidence-rescan and Flask SLA-escalation schedules. This document does not apply migrations, provision credentials, or claim runtime acceptance.

## What each signal proves

| Signal | What it proves | What it does not prove |
|---|---|---|
| Row in `public.cloud_scheduler_requests` | pg_net returned a request ID and the scheduler ledger recorded it | That an HTTP request reached Vercel |
| HTTP 2xx in `net._http_response` | The endpoint returned a successful HTTP response | That all intended work completed or downstream notifications were delivered |
| Fresh application heartbeat | The corresponding application worker reached its heartbeat update | That every downstream provider delivered a notification |
| Incident/escalation audit records | The corresponding application state transition was recorded | That an external email/SMS provider delivered a message |

The request ledger retains seven days of request IDs. Supabase pg_net stores response records in the unlogged `net._http_response` table for a default six-hour TTL. Response rows can therefore be absent because a request is still pending, its response aged out, or an unclean database shutdown lost unlogged data. Never interpret a missing response row as proof of success.

## Read-only scheduler request/response inspection

Run in the Supabase SQL Editor using an authorized operator database role. This query deliberately excludes request headers, response headers, response bodies, endpoint URLs and secrets.

```sql
SELECT
    q.scheduler_name,
    q.pg_net_request_id,
    q.requested_at,
    r.created AS response_recorded_at,
    r.status_code,
    COALESCE(r.timed_out, false) AS timed_out,
    (r.error_msg IS NOT NULL) AS has_transport_error,
    CASE
        WHEN r.id IS NULL THEN 'response_not_retained_pending_or_expired'
        WHEN r.error_msg IS NOT NULL OR r.timed_out IS TRUE THEN 'transport_error'
        WHEN r.status_code BETWEEN 200 AND 299 THEN 'http_success'
        WHEN r.status_code IS NOT NULL THEN 'http_non_success'
        ELSE 'response_without_http_status'
    END AS transport_status
FROM public.cloud_scheduler_requests AS q
LEFT JOIN net._http_response AS r
    ON r.id = q.pg_net_request_id
WHERE q.requested_at >= clock_timestamp() - interval '7 days'
ORDER BY q.requested_at DESC
LIMIT 500;
```

The query is diagnostic only. The `net._http_response` relation is pg_net's documented response store; it is unlogged and has a shorter retention window than the RescueIQ request ledger. Do not build application correctness or retry guarantees on this transient table.

## Application completion checks

Inspect the application health endpoint and the persisted worker heartbeat state for both `evidence_rescan` and `sla_escalation`. The public `/health/schedulers` endpoint is a network-free configuration/readiness check: it checks heartbeat freshness and static configuration presence, but it does not query pg_net or make an outbound scanner request.

A fresh heartbeat is the application completion signal used by the current design. For evidence rescans, separately inspect evidence scan/audit state to confirm CLEAN promotion or fail-closed quarantine. For SLA escalation, inspect escalation history and the corresponding incident/admin notification records. Provider delivery receipts are required before claiming email/SMS delivery.

## Failure handling

1. If there is no request-ledger row, inspect the matching pg_cron job's schedule and last run; the enqueue statement may not have produced a request ID.
2. If a response is retained with a transport error, timeout, or non-2xx status, inspect Supabase Postgres logs and Vercel Function logs. Do not print request headers or secrets into tickets.
3. If HTTP returned 2xx but the heartbeat is stale, treat the worker execution as incomplete or unconfirmed and inspect application logs/state before retrying.
4. Do not manually replay a scheduler request until idempotency and the current worker/claim state have been checked.
5. Preserve incident evidence and audit history. Do not delete request or response records as an operational shortcut.

## Current rollout boundary

Migration `009_audit_cloud_scheduler_requests.sql` creates the request ledger and replaces the two named cron schedules. It is source-only and has not been applied. Vault URL/secret values, endpoint deployment, pg_net delivery, scanner connectivity, and application heartbeat freshness still require separately authorized operational acceptance. PR #53 remains open and draft; no merge or deployment is authorized.

## Escalation query indexes

Migration `010_escalation_scheduler_indexes.sql` adds two supporting indexes:
- A partial index on `incidents(escalation_started_at, id)` for Critical, Pending, unassigned incidents that have not yet been escalated. Its predicate matches both NULL and whitespace-only `assigned_to` values used by the worker query, avoiding entries for already-assigned incidents.
- A composite index on `escalation_history(incident_id, event_type)` for the idempotency existence checks used by critical escalation, SLA approaching/breach and cleared-event processing.

The indexes are additive and do not alter incident or audit rows. Migration 010 is source-only and has not been applied. Index build impact on the populated database must be considered during the separately approved migration window.
