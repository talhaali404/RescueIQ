 > **NON-TARGET / DO NOT PROVISION:** These Cloud Run, GCS and Cloud KMS backup/restore jobs are outside the approved Vercel + Supabase-only production boundary. They are retained as historical/source experiments only. Do not create GCP resources or treat these templates as an approved production backup/DR system. Current platform limitations: [Cloud-Native Production Architecture](../../docs/CLOUD_NATIVE_PRODUCTION_ARCHITECTURE.md).

# RescueIQ Managed Cloud Backup Job

This Cloud Run Job is a cloud-only backup/export path. It does not use the
developer PC, local filesystem outside the managed job's temporary workspace,
Windows Task Scheduler, or a local database.

## What it backs up

- PostgreSQL objects and rows in the existing Supabase `public` schema,
  including the RescueIQ application tables and migration history.
- Private evidence objects under `private/organization-evidence/` from the
  existing Supabase S3-compatible private bucket.

Supabase-managed internal schemas are not dumped. Supabase Auth users are not
currently the RescueIQ identity source; the current application users are in
`public.users`. If Supabase Auth is adopted later, explicitly extend the
coverage manifest and recovery plan before treating this as complete.

The job uses a PostgreSQL 17 client, requires TLS, and keeps the database
password in the child process environment rather than command arguments.
Use a dedicated read-only backup database identity with sufficient privileges
to read all rows under RLS (including an approved BYPASSRLS capability) rather
than the normal application runtime identity. The actual Supabase connection
URI must be copied from the dashboard's Session Pooler or a supported direct
connection; do not use the transaction pooler for `pg_dump`.

## Encryption and publication

1. Export the `public` schema using PostgreSQL custom archive format.
2. Copy private evidence objects, verifying byte count and any stored SHA-256
   metadata against the downloaded bytes.
3. Build a manifest containing the source project reference, database dump
   hash, evidence inventory, sizes and timestamps.
4. Generate a fresh 256-bit DEK and unique 96-bit nonce for each backup.
5. Encrypt the complete archive with AES-256-GCM and authenticated metadata.
6. Wrap the DEK with Google Cloud KMS; store the KMS key resource/version,
   wrapped DEK, nonce, AAD and checksums in the encrypted artifact header.
7. Upload to a GCS bucket in an independent backup project using create-only
   generation preconditions.
8. Read the uploaded artifact back, verify its SHA-256, unwrap/decrypt it,
   authenticate the GCM tag, verify the plaintext digest, and run
   `pg_restore --list`.
9. Publish a separate `valid/<project>/<backup-id>.json` marker only after
   every verification step succeeds. An artifact without this marker is not
   a valid recovery point.

The job uses a GCS generation-guarded lease to prevent concurrent daily
executions. A lease expires after three hours; stale leases are removed only
with their observed generation. SIGTERM/SIGINT causes a failed job and the
lease is released in normal shutdown. A hard termination leaves a bounded
lease that can be reclaimed after expiry.

## Required cloud resources (not provisioned)

- Cloud Run Job and Artifact Registry image repository.
- Cloud Scheduler job with OIDC authentication to invoke the Cloud Run Jobs
  run API.
- Independent GCS backup bucket in a separate GCP project/account, with object
  versioning and an appropriate retention policy. Do not put the only backup
  copy in the same Supabase project.
- Cloud KMS key ring/key with rotation policy and separate key administrators.
- Secret Manager entries for the database URL and Supabase S3-compatible
  endpoint, region, bucket, access key ID and secret access key.
- Dedicated Cloud Run runtime service account with:
  - Secret Manager Secret Accessor on only the required secrets;
  - Cloud KMS CryptoKey Encrypter/Decrypter on the selected key;
  - GCS object create/read permissions on the backup bucket;
  - no bucket administration, key administration, project editor, or
    application deployment permissions.

The supplied `job.yaml` is a template. Replace placeholders only after the
owner approves the cloud project, destination, key, service account and cost.
No cloud project, bucket, key, secret, job, schedule or IAM grant was created.

## Configure Vercel/Supabase secrets

The database URL must use a connection method suitable for `pg_dump`.
The evidence S3 credentials must be copied from the existing Supabase Storage
S3 configuration and stored in Secret Manager. They bypass Storage RLS and
must never be exposed to browser/mobile clients or written into source.

Do not put plaintext connection strings or access keys in the job YAML,
container image, build arguments, command history, or GitHub Actions logs.

## Current limitations

- This is a source implementation, not an operational backup.
- No backup has been created or restored by this job.
- The GCS destination must be independently administered from the source
  Supabase project and have retention/versioning controls configured.
- Retention, cross-project replication, isolated restore, restore-time
  measurement and automated alert delivery remain separate acceptance tasks.
- Evidence export currently has a configurable 2 GiB total cap. Exceeding it
  fails the job rather than silently omitting objects.
- The current artifact contains the PostgreSQL public schema and evidence
  objects. Reconcile the manifest against all production data stores before
  declaring backup coverage complete.


## Isolated restore job

`restore.py` and `restore-job.yaml` provide a separate Cloud Run Job for an explicitly selected backup. The job requires different source and target Supabase project references and the exact `RESTORE_TO_ISOLATED_NON_PRODUCTION` confirmation value. It verifies the VALID marker and GCS object generation, downloads the encrypted artifact, verifies the ciphertext digest, unwraps the DEK through KMS, authenticates/decrypts AES-256-GCM, checks the database archive and every evidence object, refuses a target with existing public tables/routines/sequences/views/custom types, restores with `pg_restore --single-transaction`, compares every public table row count against the backup's shared-snapshot manifest, and checks for unvalidated constraints. A redacted restore audit record is written only after successful acceptance.

The restore job has `maxRetries: 0` to avoid an automatic second attempt against a partially restored target. A failed restore target must be discarded and reprovisioned empty before a deliberate retry. The job must use a dedicated target-project secret and service account with read-only access to the backup bucket, KMS decrypt permission, and access only to the isolated target DB secret. Never configure the live RescueIQ database as the restore target.

This is source-prepared only. No backup object exists yet, no isolated target project was selected, and no restore has been executed. The target must be a separately provisioned non-production project and its exact project reference must be checked before the operator starts the job.


## Integrity-aware cloud retention

`retention.py` and `retention-job.yaml` provide a separate Cloud Run Job. Defaults retain the newest seven backups, four weekly recovery points, twelve monthly recovery points, and apply a 400-day maximum age. Before deleting any candidate, the job checks the per-backup operation lock, verifies the GCS generation and encrypted digest, unwraps the DEK, authenticates AES-256-GCM, verifies the manifest/evidence objects and runs `pg_restore --list`. Invalid or unverified artifacts are preserved. The newest verified recovery point is always protected. A GCS audit intent is written before deletion and a confirmation record after both the artifact and VALID marker are removed. Artifacts with no VALID marker are considered incomplete/unverified; after a seven-day grace period they are removed only when the daily backup lease is inactive, the per-backup operation lock is acquired, and a separate orphan audit intent is written. Malformed markers and unknown files are preserved.

Restore, retention and replication share the same per-backup operation-lock namespace in both primary and replica buckets, with generation-guarded leases. A running restore blocks deletion; a hard-interrupted operation leaves a three-hour lease that can be safely reclaimed after expiry. Unmarked partial artifacts are never considered for deletion.

Schedule this job from Cloud Scheduler in the cloud (for example, once daily after the backup window) using OIDC to invoke the Cloud Run Jobs API. The job template and code are source-only; no Cloud Scheduler job, Cloud Run Job, GCS bucket, KMS key, IAM binding or paid resource has been created. Configure bucket versioning/retention and audit access controls before enabling automated deletion.


## Off-site replication

`replicate.py` and `replication-job.yaml` copy only encrypted artifacts that have a source VALID marker into a second GCS bucket. The destination must be in a separately administered GCP project (preferably a separate organization/account). Before copying, replication reloads both bucket metadata and requires distinct, non-empty GCP project numbers; a different bucket name in the same project is rejected. Replication then checks the source object generation and encrypted SHA-256, uses create-only object publication, verifies an existing destination object or reads back a new one, and only then publishes a destination VALID marker with the destination generation. A per-backup destination lock prevents duplicate concurrent copies. The replica remains AES-256-GCM encrypted; it does not need access to the KMS key.

Give the replication service account object read access to the primary backup bucket plus narrowly conditioned create/delete access to the shared per-backup `operation-locks/` prefix. Give it create/read access only to the replica bucket. The shared lock is required so retention cannot delete a source object while it is being replicated; do not grant bucket administration. Configure object versioning and retention on the replica bucket independently. Schedule replication after the backup job using Cloud Scheduler. The replica bucket must not share the primary bucket's project-level administrator credentials.

This is source-prepared only. No replica bucket, service account, IAM grant, scheduler, or transfer has been created or executed.


The independent replica bucket needs its own retention run, using `replica-retention-job.yaml` and a separately controlled service account in the replica project. Schedule it independently after replication. It must retain the newest verified replica and validate its KMS-wrapped artifact before deletion; do not reuse the primary bucket's retention schedule or project administrator identity. Keep old KMS key versions enabled for as long as any retained backup references them.
