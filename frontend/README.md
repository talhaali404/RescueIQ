# RescueIQ React Command Center

This is the new React + TypeScript frontend workspace. It is being introduced alongside the existing Flask/Jinja application so the current backend, SQLite databases, authentication, Gemini integration, ML classifier, and simulation modules remain untouched while the frontend is developed.

## Stack

- React + TypeScript + Vite
- Framer Motion for restrained transitions and micro-interactions
- Recharts for visual analytics
- Lucide icons
- DM Sans + Manrope typography

## Local development

From the repository root:

```bash
cd frontend
npm install
npm run dev
```

The Vite server listens on port 5173. By default it proxies API and authentication-related requests to Flask at `http://127.0.0.1:5000`. Set `RESCUEIQ_API_ORIGIN` when Flask runs at a different origin.\n\nFor the integrated Flask route, run `npm run build` from this folder, start Flask, sign in with an admin account, and open `/command-center/`. Flask serves the generated `frontend/dist` files behind the existing admin authentication. The legacy `/dashboard` route remains available as a fallback.

Start the existing Flask app separately using the repository's normal Python setup.

## Backend contract currently consumed

- `GET /api/dashboard-data` — admin dashboard incidents, stats, status counts and escalations
- `GET /api/teams` — registered response teams
- `GET /api/incidents` — geolocated incidents (available for the operations map)

All requests include browser credentials. The dashboard displays unavailable states rather than inventing live metrics when the backend cannot be reached or the session is not authorized.

## Important integration note

This folder is an additive frontend workspace; it does not replace or delete the current Flask templates. The production Flask serving/build integration and end-to-end authentication routing must be completed and tested before switching the default application entry point. The legacy app remains the safe fallback until that work is finished.

The weekly trend chart is explicitly labelled as illustrative until a historical analytics endpoint is implemented. AI outputs, simulation results and emergency decisions must remain subject to human verification.
