# RescueIQ database backup and recovery

This procedure backs up every database used by the current application layout:

- Primary application database: SQLite by default, or PostgreSQL when
  `RESCUEIQ_DATABASE_URL` is set.
- Butterfly Effect history: independent SQLite database.
- Drone Rescue simulation history: independent SQLite database.

## Create a backup

Install the normal application requirements first. For PostgreSQL deployments,
the machine running the backup also needs PostgreSQL client tools
(`pg_dump` and `pg_restore`) matching a supported server version.

Run from the repository root:

```powershell
python scripts/backup_databases.py
```

By default, backups are written under `backups/rescueiq-<UTC timestamp>/`.
Set `RESCUEIQ_BACKUP_DIR` or pass `--output-dir` to use a dedicated mounted
backup volume. The output contains a `manifest.json` with file sizes, SHA-256
checksums and verification results. SQLite copies use SQLite's online backup
API and pass `PRAGMA integrity_check`. PostgreSQL uses a custom-format
`pg_dump` archive and validates it with `pg_restore --list`.

The tool fails closed if any expected database is missing, removes an
incomplete staging directory, and does not delete older backups. PostgreSQL
passwords are passed to the child process through its environment rather than
written into the manifest or command-line arguments. Keep the backup directory
outside the public web root and restrict its filesystem permissions.

## Production scheduling and retention

Schedule the command with the host's task scheduler or backup service. A
reasonable starting policy is daily backups, more frequent PostgreSQL
point-in-time recovery through WAL archiving where the service supports it,
and encrypted off-host copies. Keep at least one independent copy outside the
application host/account. Define retention with the data owner; do not rely on
the application host as the only backup location.

The command creates backups; it does not schedule itself, encrypt files, upload
them, or delete old backups. Those responsibilities belong to the hosting
platform or an approved backup service. Do not commit backup files to Git.

## Restore drill

Perform restores into a separate, isolated test environment. Never overwrite
the active production database as a first verification step.

For SQLite, stop the application and escalation worker, preserve the current
database files, verify the manifest checksums, and copy the selected backup
files into the configured database paths. Start the app against the restored
copies and verify login, incident/report access, audit events, notifications,
Butterfly history, Drone mission history and both health endpoints.

For PostgreSQL, restore the custom archive into a new empty test database, for
example:

```bash
createdb rescueiq_restore_test
pg_restore --no-owner --dbname rescueiq_restore_test primary-postgres.dump
```

Set `RESCUEIQ_DATABASE_URL` to the test database only in the isolated
environment. Restore the Butterfly and Drone SQLite files alongside it.
Verify row counts, foreign-key relationships, authentication, incident
assignment, escalation processing and the simulation histories before
declaring the restore successful.

A successful backup command is not proof of disaster recovery. Record the
restore duration, data-loss window, operator, and any errors from each drill.
PostgreSQL point-in-time recovery requires separately configured WAL
archiving/base backups; a `pg_dump` archive is a logical backup, not PITR.


### Automated isolated SQLite restore drill

For a SQLite-only backup set, the repository also provides a safe restore-drill
command. It verifies the manifest first, restores all three SQLite files into a
new isolated directory, and runs integrity checks on the restored copies. It
never overwrites a non-empty destination or changes live application paths:

```powershell
python scripts/restore_backup.py backups/rescueiq-YYYYMMDDTHHMMSSZ ./restore-drill
```

Inspect the restored files and run the application smoke checks against those
copies in an isolated test environment. Remove the drill directory only after
the drill results have been recorded. PostgreSQL restore remains a separate
operator-led restore into a newly created test database using `pg_restore`.
