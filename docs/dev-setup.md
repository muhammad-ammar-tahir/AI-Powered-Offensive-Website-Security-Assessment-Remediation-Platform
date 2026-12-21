# Local Development Setup (Backend + Frontend)

## B1 development configuration

Use Python 3.14 with the backend uv lock. The single supported Compose
command for the development API runs from the repository root.

```bash
docker compose --env-file .env -f compose.infrastructure.yaml -f compose.backend.yaml up -d --build backend
```

This starts the API and its PostgreSQL and Redis dependencies. The worker
is outside this command. The supervisor and firewall require a separate
privileged profile and are disabled by default. Do not combine this API
with the host Uvicorn process below on the same port. The image listens
on port 8000 inside its network namespace. Compose publishes that port
only on 127.0.0.1. The database and cache publications are also loopback
only. Containers on shared networks can still reach the API internally.

### Settings precedence

- **Host process**. Start in backend/. Explicit Settings arguments override
  process variables, then backend/.env supplies missing keys, then model
  defaults apply. Names are case-sensitive. Use host-reachable database and
  Redis URLs. Restart after changes because get_settings is cached.
- **Compose**. Exported shell variables override the root .env used for
  interpolation. The infrastructure file owns the data services, networks
  and named data volumes. Supply the existing POSTGRES_USER, POSTGRES_DB,
  POSTGRES_PASSWORD, REDIS_PASSWORD, REDIS_PASSWORD_URLENCODED,
  DATABASE_URL and SERVICE_AUTH_SECRET. Match the existing volume identity.
  DATABASE_URL must target the postgres service. The encoded Redis password
  must represent the same credential as REDIS_PASSWORD. The API and worker
  environment mapping overrides their backend/.env service env_file, which
  supplies APP_SECRET_KEY and other app-only settings. Those container
  variables also precede any mounted /app/.env values. APP_ENV defaults to
  development in the mapping. Both services use redis on port 6379.
  REDIS_URL selects DB 0 for the application and both WebSocket clients.
  CELERY_BROKER_URL selects DB 1 and CELERY_RESULT_BACKEND selects DB 2.
  Use the raw REDIS_PASSWORD for the Redis service. For the URL password
  component use the UTF-8 percent encoding of that same value exactly once
  (Python urllib.parse.quote with safe=""). Never paste credentials into a
  command line or print the rendered Compose environment.
- **Host queue defaults**. For a simple redis or rediss URL, omitted Celery
  URLs inherit the application authority and use DB 1 and DB 2 respectively.
  Set both explicitly for connections with URL options. Explicit settings
  take precedence. Check existing overrides before restarting clients.
  WEBSOCKET_REDIS_URL is unused. Redis Pub/Sub channels are shared across
  logical databases, so these indices separate keys, not access rights.
- **Tests**. scripts.verify_test creates a private configuration and sets
  AEGIS_TEST_ENV_FILE. tests/conftest.py validates that file or, by default,
  backend/.env.test and applies guarded values before importing app modules.
  APP_ENV=test in the process disables dotenv loading. The runner generates
  an independent signing key. Test services use loopback ports 55432 and
  56379 and Redis databases 0, 1 and 2. No development files are rewritten.

The API requires a nonblank APP_SECRET_KEY. SERVICE_AUTH_SECRET must be
exactly 64 lowercase hexadecimal characters. Never log resolved Compose
configuration. GET /health reports liveness without dependency access.
GET /ready shares a two-second deadline across a PostgreSQL SELECT 1 and
an authenticated Redis PING. Expect 200 ready or 503 degraded. This does
not check migrations, worker delivery or privileged services.

From backend/, run `uv run --frozen python -m scripts.verify_test --b1`
for the disposable test workflow. It renders a synthetic Compose config,
checks import and error handling, migrates the isolated database, tests
normal startup, stops only the temporary Redis service and checks the
outage before teardown. Use --b1 --preflight to omit container startup.

## 1. Seed Development Users & Demo Project

The optional seed script requires an explicit process setting of
`APP_ENV=development` and matching application settings. Confirm that the
database is for local development only. The script creates head and
developer fixtures and an approved demo project. It is excluded from
the release image and does not run during API startup.

```bash
cd backend
APP_ENV=development uv run --frozen python scripts/seed_dev.py
```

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

