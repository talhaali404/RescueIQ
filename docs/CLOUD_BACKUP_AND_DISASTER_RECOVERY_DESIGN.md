# RescueIQ cloud backup and disaster recovery design

Date: 2026-12-31
Status: Architecture prepared; no backup provider, destination, KMS, or cloud job provisioned.

## Production boundary

All backup, encryption, retention, replication, and restoration operations must execute in cloud infrastructure. The developer's PC, Windows Task Scheduler, local backup scripts, local key files, and local filesystem paths are not part of the production recovery path. Cloud job temporary storage may be used only inside the managed job runtime and must be deleted after successful publication.

## Observed constraints

- The connected Supabase organization is on the Free plan. Automatic provider-managed database backups and PITR are not included.
- The existing RescueIQ Supabase database contains application data.
- Supabase Vault is installed, but a Vault secret stored only in the primary database is not independent key escrow for a disaster affecting that database/project.
- No independent backup destination, cloud KMS key, cloud backup job, or isolated restore project is provisioned.
- No backup has been created, decrypted, replicated, or restored as part of this work.
- No paid resource may be provisioned without owner approval.

## Recommended topology

1. Supabase Cron triggers a signed cloud backup-runner endpoint on an approved managed job platform. Do not run pg_dump inside a Vercel request Function or a developer workstation.
2. The cloud runner connects to Supabase PostgreSQL using an approved non-transaction-pool connection suitable for pg_dump, TLS, and a dedicated least-privilege backup identity.
3. The runner creates a consistent PostgreSQL custom-format dump. It records the source project/database identity, schema version, migration head, dump timestamp, tool version, and included/excluded schemas.
4. The runner creates a fresh random 256-bit data-encryption key (DEK) and unique 96-bit nonce for every backup. It encrypts the dump and manifest using AES-256-GCM.
5. A managed KMS wraps the DEK. Store only the wrapped DEK, KMS key identifier/version, nonce, GCM tag, and authenticated metadata beside the encrypted object. Never store plaintext DEKs or KMS credentials in the backup destination.
6. Upload the completed encrypted object to an independent cloud object-storage account/project outside the primary Supabase project. Use separate credentials, TLS, object versioning/immutability where available, and a bucket policy that prevents application credentials from deleting recovery artifacts.
7. Verify the uploaded object's size and SHA-256, then download it in the cloud runner and authenticate/decrypt it with the wrapped DEK. Verify the PostgreSQL archive listing and manifest before marking the backup VALID.
8. Record the job result in an external cloud log/monitor as well as a database backup-run record when the database is reachable. Alert on missed schedules, failures, stale backups, quota exhaustion, and restore failures.
9. A separate cloud retention job deletes only authenticated, expired artifacts after confirming that the latest known-good recovery point and all required legal holds are protected.
10. A separate isolated restore job retrieves an encrypted backup, unwraps the DEK through KMS, authenticates/decrypts, and restores into a separate non-production Supabase project or isolated PostgreSQL database. It never targets the live database.

## Backup publication state machine

- STARTED: job lock/idempotency key acquired.
- EXPORTED: PostgreSQL dump completed and archive validation passed.
- ENCRYPTED: AES-GCM encryption and KMS DEK wrapping completed.
- UPLOADED: encrypted artifact uploaded to the independent destination.
- VERIFIED: remote artifact re-read, hash checked, authenticated decryption and archive validation succeeded.
- VALID: metadata and recovery inventory committed.
- FAILED/INCOMPLETE: any timeout, KMS error, storage error, checksum mismatch, authentication failure, or interrupted step. Incomplete artifacts are never marked VALID and are cleaned only by a separate safe cleanup process.

Use a stable backup ID and idempotency key. A retry must not overwrite an existing VALID artifact; publish a new attempt/object version. Keep partial uploads separate from final immutable object keys.

## Encryption and key custody

- AES-256-GCM with a cryptographically secure unique nonce per backup.
- KMS envelope encryption: KMS wraps a fresh DEK; the DEK encrypts the dump and authenticated manifest.
- Include backup ID, source project identifier, creation time, format version, KMS key ID/version, and manifest hash in authenticated additional data.
- Key rotation creates a new KMS key version for new backups. Retain old decrypt capability until every backup encrypted under that version has expired and recovery has been tested.
- Keep KMS access separate from the primary Supabase project and from the application runtime.
- Supabase Vault may hold non-critical job trigger secrets, but it must not be the sole copy of the only recovery key.

## Retention and replication

Retention periods must be explicitly approved by the data owner and legal/privacy policy. The implementation should support daily, weekly, and monthly tiers, plus maximum age and storage-cap policies.

Never delete:
- the last known-good VALID backup;
- a backup currently being restored or verified;
- an artifact with an active legal hold;
- an artifact whose key version is unavailable;
- an artifact with unknown or failed integrity state.

Off-site replication must use a separate account/project and credentials from the primary database and application. Verify destination-side SHA-256 and decryptability; a successful upload alone is not proof of recoverability.

## Recovery drill evidence

For every drill, record:
- selected backup ID and encrypted object version;
- source database identity and schema/migration head;
- KMS key ID/version and successful unwrap;
- GCM authentication result;
- archive integrity and schema verification;
- expected synthetic record counts and relationship/constraint checks;
- restore target identity (must be isolated and empty);
- start/end timestamps, elapsed duration, measured RPO and RTO;
- cleanup confirmation for the isolated target and temporary plaintext.

Do not run a restore into the production database. Do not claim recovery until the isolated restore and data checks actually succeed.

## Required external decisions/blockers

- Confirm the required RPO/RTO and backup cadence for the emergency-service operating model.
- Select an approved cloud job platform and backup destination in a separate failure domain.
- Select/authorize a managed KMS provider and key custody model.
- Confirm budget and approve any billable resources before provisioning.
- Create or designate an isolated non-production Supabase/PostgreSQL restore target; check any branch/project cost before creating it.
- Provide authorized service identities and secrets through the provider secret manager; never paste secret values into chat or commit them.
- Verify the Supabase plan and backup entitlement if the owner later upgrades; do not infer provider backup availability from a scheduled job.

## Current acceptance state

NOT PROVISIONED. The architecture is documented, but no cloud runner, scheduler, destination, KMS key, encrypted backup, replica, or isolated restore has been created or verified.
