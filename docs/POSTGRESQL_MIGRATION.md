# PostgreSQL migration and runtime cutover

RescueIQ supports SQLite as its default local-demo database and an optional
PostgreSQL backend for the **primary application database**. The repository
includes a PostgreSQL schema, a guarded SQLite-to-PostgreSQL copy utility, and
a PostgreSQL-aware Flask database adapter.

This guide covers a local development cutover. It is not a production
deployment or emergency-service certification procedure.

## Scope

The migration covers these primary application tables:

- `users`
- `incidents`
- `response_teams`
- `app_settings`
- `escalation_history`
- `audit_events`
- `notifications`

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
- The app uses PostgreSQL only when `RESCUEIQ_DATABASE_URL` is set and the
  optional Psycopg driver is installed. Otherwise it uses SQLite.
- The migration utility uses `RESCUEIQ_POSTGRES_DSN`; the Flask runtime uses
  `RESCUEIQ_DATABASE_URL`. These are separate settings by design.

## Preparation

1. Stop the Flask web process and the RescueIQ escalation worker so the SQLite
   file cannot change during the copy.
2. Make a separate backup of the SQLite database. Verify that both the source
   and backup files exist and have the expected size. Keep both unchanged
   through the cutover and rollback window.
3. Create a dedicated PostgreSQL database. Do not use a shared database
   containing unrelated data.
4. Install the optional migration/runtime dependencies:

   ```cmd
   venv\Scripts\activate
   python -m pip install -r requirements-postgres.txt
   ```

5. Set the PostgreSQL password in the current Windows CMD session. Replace
   the placeholder locally; never paste a real password into chat or source
   control:

   ```cmd
   set "PGPASSWORD=YOUR_POSTGRES_PASSWORD"
   ```

## Run the SQLite-to-PostgreSQL copy (Windows CMD)

From the project root, set the migration connection and run the guarded copy:

```cmd
set "RESCUEIQ_POSTGRES_DSN=postgresql://postgres@localhost:5432/rescueiq"
python scripts\migrate_sqlite_to_postgres.py --source rescueiq.db --schema migrations\postgresql\001_initial_schema.sql
```

The migration script prints row counts only after successful verification. It
does not print the connection URL. If the target is not empty, stop and
provision a new dedicated database rather than deleting rows to make the
script proceed.

The same commands can be run in PowerShell by setting
`$env:PGPASSWORD` and `$env:RESCUEIQ_POSTGRES_DSN`.

## Enable the Flask PostgreSQL runtime (Windows CMD)

Only do this after the migration reports that all row counts are verified:

```cmd
set "RESCUEIQ_DATABASE_URL=postgresql://postgres@localhost:5432/rescueiq"
python -c "import app; print('PostgreSQL enabled:', app.USE_POSTGRES)"
```

The expected result is `PostgreSQL enabled: True`. Then start the local
development server:

```cmd
python app.py
```

Open `http://127.0.0.1:5000` and smoke-test login, dashboard loading, test
incident submission, incident detail/status changes, team assignment and the
`/health/ready` endpoint. Do not use real emergency reports or sensitive
personal information for testing.

For PowerShell, use `$env:RESCUEIQ_DATABASE_URL =
"postgresql://postgres@localhost:5432/rescueiq"` instead of the CMD `set`
command.

## After the copy and runtime switch

Independently verify:

- user, incident, response-team, audit, escalation and notification row counts;
- preserved IDs and foreign-key relationships;
- password hashes and login behavior using test accounts;
- incident creation, assignment contention, status changes and escalation;
- UTC timestamp interpretation and report ownership;
- backup restore and point-in-time recovery;
- connection pooling, TLS, credentials rotation and network access controls.

The adapter provides PostgreSQL-aware schema initialization, row access,
transaction handling, identity retrieval and row locks for response-team
selection/assignment. CI exercises application startup, readiness, row access,
transaction rollback, generated IDs and SQLite-to-PostgreSQL migration on
PostgreSQL 16.

Keep the original SQLite file and a tested backup untouched until PostgreSQL
runtime tests and a rollback check have passed. Additional load, failover,
recovery, security and agency integration testing is still required before
operational use.

## Rollback

Stop the Flask app and escalation worker, remove
`RESCUEIQ_DATABASE_URL` from the current terminal/session, and restart the app
without it to return to the unchanged SQLite database. In Windows CMD:

```cmd
set RESCUEIQ_DATABASE_URL=
python app.py
```

Do not delete or overwrite the SQLite source. The PostgreSQL database remains
available for investigation; do not drop it until its contents have been
reviewed and any required export has been taken.

## CI

GitHub Actions runs the migration and Flask runtime tests against a disposable
PostgreSQL 16 service. The tests cover preservation of representative rows
and IDs, identity-sequence advancement, row-count verification, rejection of
a non-empty destination, rejection of an incomplete SQLite source, readiness,
row access, transaction rollback and generated IDs.
