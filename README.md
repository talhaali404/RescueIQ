# RescueIQ
AI-Powered Emergency Intelligence & Response Platform

A hardware-free exhibition MVP built with Flask, SQLite, scikit-learn, Leaflet and Chart.js.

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

5. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

6. Start the application:

   ```powershell
   python app.py
   ```

7. Open `http://127.0.0.1:5000` in your browser.

## Demo admin account
- Email: `admin@rescueiq.local`
- Password: `RescueIQ@123`

Change the demo password and Flask secret key before any deployment. The included credentials are for local exhibition demonstration only.

## Included features
- User registration and login
- Emergency report submission
- ML-based incident category prediction (TF-IDF + Logistic Regression)
- Transparent keyword-based priority scoring
- Admin dashboard with incident statistics
- Incident detail and status/assignment management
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


## Gemini cloud incident analysis

RescueIQ can optionally use Google's hosted Gemini API to enhance incident
severity assessment and explanation. The Flask application still works without
a Gemini key by using its existing local ML/rule-based classifier.

1. Copy `.env.example` to `.env`.
2. Set `GEMINI_API_KEY` in `.env` (never commit the real key).
3. Install dependencies with `python -m pip install -r requirements.txt`.
4. Restart the Flask application.

The default model is `gemini-3.5-flash-lite`; override it with `GEMINI_MODEL`.
Gemini requests have a short timeout. If the key, network, or API is unavailable,
incident reporting continues with the existing fallback. Gemini cannot lower
a severity level already detected by the local safety rules. AI output is
decision support and does not replace a human emergency dispatcher.
