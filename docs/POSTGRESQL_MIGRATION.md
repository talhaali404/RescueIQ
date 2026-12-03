# PostgreSQL migration (phase 1)

This repository now contains a PostgreSQL schema and a guarded, non-destructive
copy utility for the **primary RescueIQ application database**. This is a
migration foundation, not a runtime cutover: the current Flask application
still connects to SQLite through `RESCUEIQ_DB_PATH`. Do not set a PostgreSQL URL
in the application and assume the web app has switched databases.

## Scope

The migration covers these primary application tables:

- `users`
- `incidents`
- `response_teams`
- `app_settings`
- `escalation_history`
- `audit_events`

Butterfly Effect and Drone Rescue remain separate simulation modules with their
own SQLite databases. They are intentionally not mixed into the primary
incident database by this migration.

## Safety properties

- The SQLite source is opened read-only and is never modified or deleted.
- The destination must be a dedicated, fresh PostgreSQL database. The script
  refuses to copy if any target business table already contains rows.
- IDs are preserved and PostgreSQL identity sequences are advanced beyond the
  imported IDs.
- The script copies in foreign-key-safe order and verifies every table's row
  count before committing.
- A failed copy is rolled back by PostgreSQL's transaction.
- No production database, app environment variable, or Jenkins deployment is
  changed automatically.

## Preparation

1. Create a dedicated PostgreSQL database using a managed PostgreSQL service
   or a locally administered PostgreSQL instance. Do not use a shared database
   containing unrelated data.
2. Stop the Flask web process and the RescueIQ escalation worker so the SQLite
   file cannot change during the copy.
3. Make a separate, verified backup of the SQLite database file. Keep the
   original and backup unchanged until the migration has been independently
   checked.
4. Install the optional migration dependencies:

   ```powershell
   python -m pip install -r requirements-postgres.txt
   ```

5. Set the PostgreSQL connection URL in the current terminal. Keep credentials
   out of source control and chat:

   ```powershell
   $env:RESCUEIQ_POSTGRES_DSN = "postgresql://USER:PASSWORD@HOST:5432/DATABASE"
   ```

## Run the copy

If the primary SQLite database is in the project root:

```powershell
python scripts/migrate_sqlite_to_postgres.py --source .\rescueiq.db
```

If the app uses a custom `RESCUEIQ_DB_PATH`, pass that exact file instead:

```powershell
python scripts/migrate_sqlite_to_postgres.py --source "D:\RescueIQData\rescueiq.db"
```

The script prints row counts only after successful verification. It does not
print the connection URL. If the target is not empty, stop and provision a new
dedicated database rather than deleting rows to make the script proceed.

## After the copy

Before any runtime cutover, independently verify:

- user, incident, response-team, audit and escalation row counts;
- preserved IDs and foreign-key relationships;
- password hashes and login behavior using test accounts;
- incident creation, assignment contention, status changes and escalation;
- UTC timestamp interpretation and report ownership;
- backup restore and point-in-time recovery;
- connection pooling, TLS, credentials rotation and network access controls.

The application can now be configured to use the PostgreSQL backend after the
copy is verified. The adapter provides PostgreSQL-aware schema initialization,
row access, transaction handling, identity retrieval and row locks for response
team selection/assignment. CI exercises application startup, readiness, row
access, transaction rollback and generated IDs on PostgreSQL 16.

For a controlled cutover, keep the web app and worker stopped while copying,
verify all data, then set `RESCUEIQ_DATABASE_URL` to the same target database
and install `requirements-postgres.txt`. Start one instance first and perform
the documented smoke checks before restoring traffic. Keep the original SQLite
file and a tested backup untouched until the cutover and rollback window are
formally closed. Additional load, failover, recovery, security and agency
integration testing is still required before operational use.

## Rollback

Because the script is a one-way copy and leaves SQLite unchanged, the current
application remains on its existing SQLite database. If verification fails,
discard the **new empty/test PostgreSQL database** and investigate; do not
delete or overwrite the SQLite source. A later runtime cutover must have its
own tested rollback procedure.

## CI

GitHub Actions runs the migration tests against a disposable PostgreSQL 16
service. The tests cover preservation of representative rows and IDs,
identity-sequence advancement, row-count verification, rejection of a
non-empty destination, and rejection of an incomplete SQLite source.
