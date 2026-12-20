# RescueIQ Premium Command Center

The React command center is an additive admin interface. The existing Flask application, SQLite/PostgreSQL data layer, 3D simulation modules, incident workflows and Gemini-assisted analysis remain the source of truth.

## Development

```bash
cd frontend
npm install
npm run dev
```

The Vite development server proxies `/api`, `/login`, `/logout`, `/report` and `/dashboard` to Flask (`http://127.0.0.1:5000` by default). Set `RESCUEIQ_API_ORIGIN` to override the backend origin.

## Production build

```bash
cd frontend
npm install
npm run build
```

Flask serves the generated `frontend/dist` bundle at `/command-center` for authenticated administrators. The legacy dashboard remains available at `/dashboard`. Build the frontend before starting production deployment.

AI-assisted outputs are decision support only. Human dispatchers must verify incident details and response decisions.