> **Production boundary (2026-12-31):** This document describes legacy host/filesystem-oriented backup scripts for local development or an explicitly selected self-hosted environment only. It is NOT the RescueIQ production backup design. Production must use cloud-scheduled backups, a separate cloud destination, managed key custody, cloud retention/replication, and an isolated cloud restore drill. No local PC, Task Scheduler, local key file, or manual developer-PC backup may be required. The connected Supabase organization is Free and has no automatic backup/PITR entitlement; an independent cloud destination and KMS/key escrow are not provisioned. Any billable resource requires explicit approval.

# RescueIQ encrypted off-site database backup

The repository creates timestamped local database backups with a versioned manifest, SHA-256 checksums, SQLite integrity checks and PostgreSQL archive validation. The Windows/local workflow now supports an AES-256-GCM authenticated RIBK v1 envelope through scripts/backup_crypto.py and PowerShell wrappers. Restic remains an optional, separate encrypted replication layer when an already-owned approved remote repository is available. The replication job verifies the latest local plaintext backup first and does not initialize, prune, forget or delete remote snapshots.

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

## Local AES-256-GCM backup encryption (Windows)

The local encryption workflow does not require Restic or a paid destination. It uses the existing cryptography dependency.

1. Create a new key file in a protected location outside the repository and backup directories:
   `python scripts/backup_crypto.py generate-key --output "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key"`
2. Store an offline recovery copy of the key separately from the encrypted backup media. Do not commit or upload the key.
3. Create, verify and encrypt the backup:
   `.scriptsackup_and_encrypt.ps1 -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key"`
4. To remove the ordinary plaintext backup directory after authenticated decrypt-and-verify succeeds, add `-RemovePlaintextAfterEncryption`. This is not guaranteed secure erasure on SSDs, snapshots, journals or cloud-sync systems.
5. Recover into a new isolated directory:
   `.scriptsdecrypt_backup.ps1 -EncryptedFile "D:\RescueIQEncryptedBackups\rescueiq-<timestamp>.ribk" -KeyFile "D:\RescueIQ-KeyVault\rescueiq-backup-v1.key" -RestoreDirectory "D:\RescueIQRecovery\restore-01"`

RIBK v1 authenticates its canonical JSON header as AES-GCM AAD and authenticates all ciphertext with the GCM tag. A wrong key, altered header, modified ciphertext or truncated file must fail closed. The key identifier is not the key. Keep each retired key until all backups encrypted under it expire under the approved retention policy.

PostgreSQL database restore is a separate, explicit operation. Provision a new empty isolated database and use scripts/restore_postgres_backup.py with the exact target database name confirmation. Never use the live application database as a restore target. SQLite restore copies verified files into a new isolated directory only.

No encryption/decryption operation, restore drill, Windows ACL inspection or operational acceptance has been performed as part of repository changes.
