# Local Development Setup (Backend + Frontend)

## 1. Seed Development Users & Demo Project

> **DEV ONLY** — The seed script refuses to run when `APP_ENV=production`.

```bash
cd backend
uv run python scripts/seed_dev.py
```

This creates:
- `head@local` / `devpassword` (role: `head`)
- `dev@local` / `devpassword` (role: `developer`)
- `Demo Staging Web App` project with an approved scope.

## 2. Start Backend & Frontend

Terminal 1 (Backend on `127.0.0.1:8000`):

```bash
cd backend
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Terminal 2 (Frontend on `127.0.0.1:5173`):

```bash
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

Ensure `frontend/.env` has:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
VITE_WS_URL=
VITE_DEMO_MODE=false
```

