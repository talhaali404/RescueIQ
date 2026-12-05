![RescueIQ project banner](assets/project-banner.svg)

# RescueIQ — AI-Powered Emergency Intelligence & Response Platform

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-Web%20App-000000?logo=flask)
![SQLite](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite)
![ML](https://img.shields.io/badge/Machine%20Learning-scikit--learn-F7931E?logo=scikitlearn&logoColor=white)
![Status](https://img.shields.io/badge/Project-Academic%20Prototype-0EA5E9)

**RescueIQ** is a hardware-free academic exhibition prototype designed to support emergency reporting, incident intelligence, prioritization, monitoring, and response coordination.

The project combines a Flask web application, a local machine-learning workflow, interactive mapping, and optional Gemini-powered incident analysis.

> **Important:** RescueIQ is a demonstration prototype, not a production emergency-dispatch system. Predictions and priority scores require human review.

## Overview

RescueIQ aims to make emergency information easier to submit, understand, and manage through a centralized web interface.

### Key capabilities

- User registration and login
- Emergency incident reporting
- Incident category prediction using TF-IDF and Logistic Regression
- Transparent keyword-based priority scoring
- Admin dashboard with incident statistics
- Incident details, status updates, and assignment management
- Interactive map markers for incidents with coordinates
- Sample incidents for demonstration and testing
- Butterfly Effect Engine for hypothetical disaster-chain simulations
- Optional Gemini API analysis with local fallback

### Technology

| Area | Technology |
|---|---|
| Backend | Python, Flask |
| Database | SQLite |
| Machine learning | scikit-learn, TF-IDF, Logistic Regression |
| Maps | Leaflet |
| Charts | Chart.js |
| Cloud AI option | Google Gemini API |

## Run locally on Windows

### Requirements

- Python 3.10 or newer
- VS Code (recommended)
- Internet connection for map tiles and CDN-hosted frontend libraries

### Installation

1. Clone or download this repository.
2. Open the project folder in VS Code.
3. Create a virtual environment:

   ```powershell
   py -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, use Command Prompt:

   ```bat
   venv\Scripts\activate.bat
   ```

4. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

5. Configure your environment variables if using optional Gemini analysis. See **Gemini integration** below.
6. Start the application:

   ```powershell
   python app.py
   ```

7. Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

## Demonstration workflow

1. Sign in using the locally configured demonstration admin account.
2. Review the sample incidents on the dashboard.
3. Submit a new report through **New Report**.
4. Add latitude and longitude to display the incident on the map.
5. Open an incident to review its details and update its status or assignment.
6. Register a regular user to explore the reporting workflow.

Example test incident:

> A car crash happened near the university. One person is unconscious and two people are injured.

## Butterfly Effect Engine

The admin navigation includes a separate **Butterfly Effect** simulation area. It stores simulation history in `butterfly_effect.db`, separate from the main `rescueiq.db` database.

The engine demonstrates hypothetical disaster chains, warnings, prevention guidance, scenario comparison, history, analytics, and browser print-to-PDF.

These are rule-based academic simulations, not real-world disaster forecasts.

## Gemini integration (optional)

RescueIQ can optionally use Google's hosted Gemini API to support incident severity assessment and explanation. The app retains its local ML and rule-based fallback when Gemini is unavailable.

1. Copy `.env.example` to `.env`.
2. Add your key to `GEMINI_API_KEY` in `.env`.
3. Keep `.env` private and never commit a real API key.
4. Restart the Flask application.

The configured default model is `gemini-3.5-flash-lite`; it can be overridden with `GEMINI_MODEL`. Requests use a short timeout. If the key, network, or API is unavailable, incident reporting continues with the existing fallback. Local safety rules prevent Gemini from lowering an already detected severity level.

## Safety, privacy & limitations

- This is an academic demonstration prototype, not a real emergency dispatch service.
- AI classifications, explanations, and priority scores can be wrong; a trained human must review them.
- The ML training examples are small demonstration data, not a validated operational dataset.
- Do not enter real people's sensitive or confidential information.
- Maps and externally hosted frontend libraries require an internet connection.
- Before any deployment, configure a strong Flask secret key, secure authentication, and production-grade hosting and data protections.

## Project purpose

RescueIQ explores how web development, machine learning, mapping, and AI-assisted analysis can work together to support emergency-information workflows in a demonstrable academic prototype.
