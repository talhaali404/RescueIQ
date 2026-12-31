# Cloud Scheduler — RescueIQ Managed Jobs

Use Cloud Scheduler to invoke Cloud Run Jobs. These schedules run entirely in Google Cloud and do not require Vercel Cron, a developer PC, Windows Task Scheduler, or a local worker.

## Suggested order and cadence

| Job | Suggested schedule (UTC) | Purpose |
|---|---|---|
| `rescueiq-cloud-backup` | Daily 02:17 | Export PostgreSQL public schema and private evidence, AES-256-GCM encrypt, KMS-wrap DEK, read back and publish VALID marker |
| `rescueiq-cloud-backup-replication` | Daily 03:00 | Copy verified encrypted artifacts and VALID markers to the separate replica project |
| `rescueiq-cloud-backup-retention` | Weekly Sunday 04:00 | Enforce primary retention after backup/replication |
| `rescueiq-replica-backup-retention` | Weekly Sunday 05:00 | Enforce replica retention independently |

Adjust the times only after reviewing the Supabase maintenance window and expected database activity. Cloud Scheduler starts each Cloud Run Job execution; it does not wait for the full backup/restore process.

## IAM model

Create a dedicated Scheduler service account. Grant it only `roles/run.invoker` on the four named Cloud Run Jobs. Google documents that this role includes `run.jobs.run`. Do not grant Project Editor or Cloud Run Admin.

Each Cloud Run Job must use its own runtime service account with only the required Secret Manager, Cloud KMS, and GCS permissions described in `README.md`. The Scheduler service account must not receive access to database URLs, S3 credentials, KMS keys, or backup objects.

## Command template

Replace placeholders only after the owner approves the Google Cloud project and cost. The command below creates one Scheduler job; repeat for each Cloud Run Job and schedule.

```sh
gcloud scheduler jobs create http rescueiq-backup-daily \
  --location=REGION \
  --schedule="17 2 * * *" \
  --time-zone="UTC" \
  --uri="https://run.googleapis.com/v2/projects/PROJECT_ID/locations/REGION/jobs/rescueiq-cloud-backup:run" \
  --http-method=POST \
  --oauth-service-account=SCHEDULER_SERVICE_ACCOUNT_EMAIL \
  --oauth-token-scope="https://www.googleapis.com/auth/cloud-platform" \
  --attempt-deadline="30s"
```

Before enabling the schedule, grant the Scheduler service account `roles/run.invoker` on that specific job. Confirm the Cloud Scheduler service agent can mint tokens for the configured service account. Use OAuth tokens for the Google APIs endpoint; do not use an unauthenticated HTTP target.

## Operational checks

- Alert on Cloud Scheduler delivery failures and Cloud Run Job execution failures.
- Confirm the backup job wrote a new VALID marker before replication starts.
- Confirm the replica marker and destination generation exist before retention runs.
- Keep a gap between jobs sufficient for the largest observed execution; configure a failure alert rather than silently overlapping schedules.
- Keep manual execution disabled for production users except authorized operators.
- Record schedule changes in the infrastructure audit.

## Status

Schedule templates and run order are documented only. No Cloud Scheduler job, service account, IAM binding, Cloud Run Job, bucket, or paid resource has been created or enabled.

References:
- [Cloud Run: Execute jobs on a schedule](https://cloud.google.com/run/docs/execute/jobs-on-schedule)
- [Cloud Run IAM permissions](https://cloud.google.com/run/docs/reference/iam/permissions)
