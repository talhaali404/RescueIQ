<div align="center">
  <img src="static/images/rescueiq-logo.svg" alt="RescueIQ logo" width="180">
  <h1>RescueIQ</h1>
  <p><strong>AI-Powered Emergency Intelligence &amp; Response Platform</strong></p>
</div>

A hardware-free exhibition MVP built with Flask, SQLite/PostgreSQL, scikit-learn, Leaflet and Chart.js.

## Requirements
- Python 3.10 or newer
- VS Code (recommended)
- Internet connection for map tiles and CDN-hosted frontend libraries

## Setup (Windows PowerShell)
1. Extract the ZIP file.
2. Open the `RescueIQ` folder in VS Code.
3. Open Terminal > New Terminal.
4. Create a virtual environment:

   ```powershell
   py -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, use Command Prompt and run:
   `venv\Scripts\activate.bat`

5. Install the base dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

6. To enable the optional TF-IDF + Logistic Regression classifier, install the ML extra:

   ```powershell
   python -m pip install -r requirements-ml.txt
   ```

   Without this optional file, the app uses its built-in keyword fallback for category suggestions. The fallback is not an equivalent ML model.

7. Start the application:

   ```powershell
   python app.py
   ```

8. Open `http://127.0.0.1:5000` in your browser.

## Demo admin account
- Email: `admin@rescueiq.local`
- Password: `RescueIQ@123`

The included credentials and sample records are for local exhibition demonstration only.

## Production configuration (initial hardening)

The application now uses a random, process-local signing key for local development when no `SECRET_KEY` is set. This means development sessions may expire after a restart. Production startup refuses to run without an explicitly configured secret key.

For a PowerShell deployment environment, set the following values before starting the app:

```powershell
$env:RESCUEIQ_ENV = "production"
$env:RESCUEIQ_DEMO_MODE = "0"
$env:SECRET_KEY = "<generate-and-store-a-long-random-secret>"
$env:RESCUEIQ_ADMIN_EMAIL = "admin@example.org"
$env:RESCUEIQ_ADMIN_PASSWORD = "<unique-password-at-least-16-characters>"
$env:RESCUEIQ_DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/DATABASE"
```

For PostgreSQL runtime support, install the optional database driver profile before startup:

```powershell
python -m pip install -r requirements-postgres.txt
```

Set `RESCUEIQ_DATABASE_URL` only after completing the SQLite-to-PostgreSQL copy and verification procedure in [docs/POSTGRESQL_MIGRATION.md](docs/POSTGRESQL_MIGRATION.md). When this variable is absent, the app continues to use SQLite for local demos. When it contains a PostgreSQL URL, the primary RescueIQ database uses PostgreSQL. Butterfly and Drone simulation modules continue to use their separate SQLite databases. PostgreSQL runtime behavior is covered by a PostgreSQL 16 CI smoke test; this is not by itself a nationwide production certification.

On Linux, install Gunicorn separately and run the web server and escalation worker as separate managed processes:
```bash
gunicorn --workers 4 --bind 127.0.0.1:8000 wsgi:application
python worker.py
```

On Windows, use a production WSGI server such as Waitress (install it separately), for example:
```powershell
waitress-serve --listen=127.0.0.1:8000 wsgi:application
```

Generate the secret with a secure password manager or a cryptographically secure generator, and store it in your deployment secret manager rather than source control. Do not paste real secrets into GitHub, README files, screenshots or chat.

In production mode:
- Debug mode is disabled.
- Secure, HttpOnly and SameSite=Lax session cookie settings are applied; HTTPS is still required.
- CSRF tokens are checked for HTML form submissions and JSON state-changing API requests.
- Login and registration requests are rate-limited; production uses the shared PostgreSQL-backed counter store automatically when `RESCUEIQ_DATABASE_URL` is configured. Redis (`redis://` or `rediss://`) is also supported as an explicit alternative.
- Request bodies are limited to 1 MiB. Account names, email addresses, passwords and incident fields have server-side length/format bounds.
- The primary application database can use PostgreSQL when `RESCUEIQ_DATABASE_URL` is configured and the optional Psycopg dependency is installed. Butterfly and Drone simulation stores remain separate SQLite databases.
- Authenticated API responses use `Cache-Control: no-store` to reduce exposure through browser and intermediary caches.
- The published demo administrator is not automatically created.
- Fictional sample incidents and sample response teams are not seeded.
- On first startup, an administrator is created only when both production admin environment variables are supplied. If no admin exists, configure these values and restart.

Important: use a fresh, access-controlled production database. If a database already contains the published demo administrator, changing environment variables does not remove that existing account or its password. This initial hardening is not a complete production deployment recipe: use a production WSGI server, HTTPS, managed database, CSRF protection, monitoring and backups before exposing the system.

## Included features
- User registration and login
- Emergency report submission
- ML-based incident category prediction (TF-IDF + Logistic Regression)
- Transparent keyword-based priority scoring
- Admin dashboard with incident statistics
- Incident detail, response activity timeline, and status/assignment management
- Account-scoped notifications for new incidents and citizen status/assignment updates
- Notification inbox with unread/read controls
- Admin response team management
- Map markers for incidents with coordinates
- Sample incidents for immediate demonstration

## Demo flow
1. Sign in with the demo admin account.
2. Open Dashboard and inspect sample incidents.
3. Click New Report and submit a sample emergency.
4. Add latitude and longitude to place the incident on the map.
5. Open the incident and change status / assign a team.
6. Register a regular user to demonstrate the reporting workflow.

Suggested test description:
"A car crash happened near the university. One person is unconscious and two people are injured."

## Important limitations
- This is an academic demonstration prototype, not a real emergency dispatch service.
- AI predictions and priority scores can be wrong. They must be reviewed by a trained human.
- Do not submit real people's sensitive information.
- Maps and external libraries need an internet connection.
- The ML training examples are small demonstration data, not a validated operational dataset.

## Butterfly Effect Engine
The admin navigation includes a separate Butterfly Effect Engine. It stores its
simulation history in `butterfly_effect.db`, separate from `rescueiq.db`.

After login as admin, open **Butterfly Effect** from the top navigation. The
engine provides hypothetical disaster chains, warnings, prevention guidance,
scenario comparison, history, analytics, and browser print-to-PDF.

These are rule-based academic simulations, not real-world disaster forecasts.

## Operational health checks

The app exposes two minimal health endpoints for a reverse proxy or service supervisor:
- `GET /health/live` confirms the Flask process is responding.
- `GET /health/ready` confirms the primary database is reachable, required core tables exist, and the configured shared rate-limit backend responds (PostgreSQL or Redis).

Both endpoints return `Cache-Control: no-store`. These checks are basic process/database probes, not a complete monitoring or disaster-recovery system.

Administrators can inspect recent incident lifecycle events through the authenticated `GET /api/audit-events?limit=50` endpoint. The limit is restricted to 1–200 events.

Authentication abuse protection:
- Login accepts at most 5 POST attempts per source IP per minute.
- Registration accepts at most 5 POST attempts per source IP per hour.
- A 429 response is returned when a limit is exceeded.
- Local development defaults to in-memory counters; these reset on restart and are not shared between processes.
- Production requires shared rate-limit storage. With PostgreSQL enabled, RescueIQ automatically selects its atomic PostgreSQL counter backend when `RESCUEIQ_RATE_LIMIT_STORAGE_URI` is unset or `memory://`. To use Redis instead, explicitly set `RESCUEIQ_RATE_LIMIT_STORAGE_URI` to `redis://` or `rediss://`; use an authenticated, network-restricted service and prefer TLS (`rediss://`) across untrusted networks. Do not commit Redis credentials.
- If deployed behind a reverse proxy, configure trusted proxy handling carefully before relying on client IP-based limits. Do not blindly trust arbitrary forwarded-IP headers.

All application responses include baseline browser security headers. Production responses also include HSTS; only enable production mode when HTTPS is correctly configured at the reverse proxy or hosting layer.

## Email password recovery

The app supports expiring one-time password reset links through configured SMTP. See [docs/ACCOUNT_RECOVERY.md](docs/ACCOUNT_RECOVERY.md) for required environment settings and security behavior. Email delivery remains disabled until a sender, SMTP host and public HTTPS base URL are configured.

## Administrator MFA

Production administrator accounts require TOTP multi-factor authentication and one-time recovery codes. See [docs/ADMIN_MFA.md](docs/ADMIN_MFA.md) for enrollment, sign-in and operational limitations.

## Database backups and recovery

Create a verified backup of the primary database and both simulation databases with:

```powershell
python scripts/backup_databases.py
```

The utility writes a timestamped backup folder (ignored by Git), a SHA-256
manifest, and performs SQLite integrity checks or PostgreSQL archive validation.
For scheduling, off-host encryption/retention, and isolated restore drills, see
[docs/DATABASE_BACKUP_RECOVERY.md](docs/DATABASE_BACKUP_RECOVERY.md). A backup
command alone does not establish a tested disaster-recovery capability.

## PostgreSQL migration and runtime

The primary RescueIQ database supports both SQLite (default) and optional PostgreSQL runtime mode. A guarded SQLite-to-PostgreSQL data-copy utility and the initial PostgreSQL schema are included. Install `requirements-postgres.txt` and follow [`docs/POSTGRESQL_MIGRATION.md`](docs/POSTGRESQL_MIGRATION.md) for backup, migration, verification, runtime configuration and rollback guidance.

The migration utility never changes or deletes the SQLite source and refuses to copy into a non-empty target. Set `RESCUEIQ_DATABASE_URL` only after the copy has completed and row counts have been verified. Keep the original SQLite file and a separate backup until PostgreSQL runtime smoke tests and rollback checks have passed. Butterfly and Drone simulation databases remain separate SQLite stores.


## Gemini cloud incident analysis

The incident intake form's existing cloud-analysis consent option can use Google's
hosted Gemini API. Add your key to a local `.env` file in the project root:

```env
GEMINI_API_KEY=your_google_ai_studio_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

Install dependencies with `python -m pip install -r requirements.txt`, then restart
Flask. Do not commit `.env` or paste the key into GitHub. Gemini is used only when
the reporter enables cloud analysis. If Gemini is unavailable, RescueIQ continues
with its existing local incident-analysis fallback. AI output is a triage aid and
must be reviewed by a human dispatcher.
