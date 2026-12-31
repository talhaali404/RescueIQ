> **No-purchase Vercel + Supabase profile:** Supabase Free does not include automatic database backups. The Restic workflow below is optional and only applies if the operator already has an approved remote repository and Restic installed. Do not create or purchase a backup destination for the current deployment. The zero-cost baseline is the existing local backup script plus manifest verification and an encrypted copy to an already-owned separate drive/cloud destination. The current database backup output is checksummed but not encrypted by itself.

# RescueIQ encrypted off-site database backup

The repository already creates timestamped local database backups with a manifest, SHA-256 checksums, SQLite integrity checks and PostgreSQL archive validation. This addition prepares a separate Restic replication step. Restic encrypts backup data before it leaves the host. The replication job verifies the latest local backup first and does not initialize, prune, forget or delete remote snapshots.

## Required infrastructure

- A separate off-site object-storage account/bucket or repository endpoint (S3-compatible, SFTP, REST server, Backblaze B2, Azure, Google Cloud Storage, Swift or an approved rclone backend).
- Restic installed on the backup host.
- A repository password file provisioned through a secret manager or protected host-side file.
- Dedicated remote credentials scoped to this backup repository.
- Network egress from the backup host to the chosen provider.
- A local backup directory populated by the existing RescueIQ backup service.

## One-time repository initialization

Create the remote repository only after the storage owner approves the provider, region, retention and credentials. Check that the destination is new and empty before initializing; do not point initialization at an existing repository.

Example for an S3-compatible destination:

- Set RESTIC_REPOSITORY to s3:https://s3.example.invalid/BUCKET/rescueiq-backups
- Set RESTIC_PASSWORD_FILE to a protected absolute path.
- Set the provider's credentials in the systemd environment file or managed secret store (for AWS-compatible S3: AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY and AWS_DEFAULT_REGION).
- Create the password file owned by the backup service account with restrictive permissions (mode 0600) and store a separately protected recovery copy of the password.
- Run restic init manually once, after confirming the repository destination is empty.

Never commit the environment file, repository password or cloud credentials. Restic cannot recover encrypted data without the repository password.

## Runtime configuration

Create /etc/rescueiq/offsite-backup.env with mode 0600 and ownership restricted to the backup service account (or use a root-managed secret delivery mechanism that grants only that service account read access):

- RESCUEIQ_BACKUP_DIR=/var/backups/rescueiq
- RESTIC_REPOSITORY=the approved remote repository URL
- RESTIC_PASSWORD_FILE=/etc/rescueiq/restic-password
- RESCUEIQ_BACKUP_MAX_AGE_SECONDS=86400 (default; 24 hours)
- Provider-specific credentials
- RESCUEIQ_ALERT_WEBHOOK_URL or both RESCUEIQ_ALERT_TELEGRAM_TOKEN and RESCUEIQ_ALERT_TELEGRAM_CHAT_ID for failure alerts (server-side only)

Install the replication and repository-check units/timers from deploy/systemd. Create /var/lib/rescueiq-restic/cache owned by the rescueiq service account. Enable the existing local backup timer, the off-site replication timer and the weekly repository integrity-check timer. The weekly check runs restic check and verifies that a recent RescueIQ snapshot exists; schedule a full restic check --read-data during an approved off-peak window when repository size permits. The off-site script finds the newest completed backup directory, verifies its manifest and every database file, then invokes Restic backup. A failed verification or transfer exits non-zero for monitoring/alerting.

## Retention and immutability

The replication job intentionally does not run restic forget or prune. Define retention with the data owner and legal policy first. Prefer provider-side versioning/object lock or a separately reviewed Restic retention job with tested recovery. Do not configure automatic deletion until retention, legal hold and recovery requirements are approved. Keep the off-site account separate from application credentials and restrict delete permissions where provider policy permits.

## Recovery

1. Provision a clean isolated restore host and install the same supported Restic version.
2. Supply the repository URL and password file securely.
3. Run restic snapshots and select the intended snapshot; do not use a live production restore target.
4. Restore into a new empty isolated directory using restic restore SNAPSHOT_ID --target /srv/rescueiq-restore.
5. Locate the timestamped RescueIQ backup folder in the restored tree and run scripts/verify_backups.py against it.
6. For PostgreSQL, restore the custom archive into a newly created isolated staging database with pg_restore using an explicit owner/role plan. For SQLite, use the existing isolated restore utility only with a new empty destination.
7. Record restore timestamp, snapshot ID, manifest verification, DB integrity result, measured RPO and elapsed recovery time. Do not repoint production services or overwrite live databases as part of this drill.

## Resource and security requirements

The local backup host needs disk for at least the retained local backup window plus temporary staging; the existing script creates an additional staging copy during publication. Size disk from actual DB growth and retention. The Restic cache is separate and must be monitored. Encrypt in transit with provider TLS, encrypt at rest with Restic, protect the password file and remote credentials, restrict logs and alert on missed/failed backups. The off-site account must not share application access keys.

## Operational status

This is a prepared workflow only. No repository has been initialized, no credentials or remote bucket have been provisioned, and no off-site backup has been transferred or restored by this change.
