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
