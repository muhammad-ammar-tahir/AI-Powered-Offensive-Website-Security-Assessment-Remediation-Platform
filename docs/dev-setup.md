# Developing AEGIS on Linux

For the compiled installation use the [operator guide](operator-guide.md).
The **root** contains `README.md`, `compose.release.yaml`, `backend/`, `cli/`
and `frontend/`. All other directories below are relative
to that root. Use a clean copy with no inherited deployment credentials.

| Mode | Dashboard | API | PostgreSQL and Redis |
| --- | --- | --- | --- |
| Compiled release | 127.0.0.1:8765/dashboard | Same origin under /api/v1 | Internal only |
| Development | 127.0.0.1:5173/dashboard | 127.0.0.1:8000/api/v1 | 127.0.0.1 ports 5432 and 6379 |
| Guarded tests | Temporary browser fixtures | Local mocks or disposable API | 127.0.0.1 ports 55432 and 56379 |

## First run without services

Use Python 3.14.10 and uv 0.13.13 for parity with CI. The lockfiles are
specific to each Python project. Use [CLI setup](../cli/README.md) for the
separate CLI environment. From **backend/** run the following. The first
sync requires the locked dependencies in the uv cache or registry access.

```bash
uv sync --locked
.venv/bin/python -m scripts.verify_test --preflight
.venv/bin/python -m scripts.verify_test --s8
```

Expect the configuration guards and the offline importer contract to pass.
No PostgreSQL, Redis, provider key or development account is needed here.
The runner creates its own temporary settings. Keep any existing `.env.test`
private and unchanged. See [the test contract](../CONTRIBUTING.md) for
discovery, CI jobs and recovery. To inspect a rendered example without
installing Python see the [offline demonstration](../README.md#offline-demonstration).

## Existing development installation

Only use a dedicated development database. Have its owner confirm the
matching Alembic head and project accounts before starting the API. The
development CLI does not apply migrations. The optional
`backend/scripts/seed_dev.py` writes sample records, requires explicit
`APP_ENV=development` and matching application settings, and is excluded
from the release. It is unnecessary for the guarded tests.

Start with the names in `.env.example`, `backend/.env.example` and
`frontend/.env.example`. Provision missing settings privately, keep secret
files owner-only and never replace an existing file with an example. The
single supported development Compose invocation below changes local state,
can download images and uses persistent development volumes. Run only after
checking the configuration and ports, from **the repository root**.

```bash
docker compose --env-file .env -f compose.infrastructure.yaml -f compose.backend.yaml up -d --build backend
```

This starts the API and its PostgreSQL and Redis dependencies. The worker
is outside this command. The supervisor and firewall require a separate
privileged profile and are disabled by default. Do not also start a host API
on the same port. The image listens on port 8000 inside its network namespace. Compose publishes that port
only on 127.0.0.1. The database and cache publications are also loopback
only. Containers on shared networks can still reach the API internally.

### Settings precedence

- **Host process**. Start in backend/. Explicit Settings arguments override
  process variables. For development, backend/.env supplies missing keys, then model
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

Set APP_ENV in the process before importing the settings module. Explicit
production and test processes ignore development dotenv files. An unset
APP_ENV selects development dotenv loading. See the
[release rotation runbook](rotation.md) for credential generation and recovery.
Production requires separate 64-character lowercase hex signing and service
keys plus authenticated database and Redis settings. Development and tests
require a nonblank APP_SECRET_KEY. SERVICE_AUTH_SECRET must be
exactly 64 lowercase hexadecimal characters. Never log resolved Compose
configuration. GET /health reports liveness without dependency access.
GET /ready shares a two-second deadline across a PostgreSQL SELECT 1 and
an authenticated Redis PING. Expect 200 ready or 503 degraded. This does
not check migrations, worker delivery or privileged services.

## React development server

Use Node 24.22.2 with npm and the dependencies installed from
`frontend/package-lock.json` in a clean development copy. CI uses npm clean
install and a separate compiled preview. The CLI never starts Vite.
For local development use the following public values in `frontend/.env`
after checking existing overrides. No VITE variable may contain a credential.

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
VITE_WS_URL=ws://127.0.0.1:8000
VITE_DEMO_MODE=false
```

From **frontend/**, with port 5173 free, start the UI in its own terminal.

```bash
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [the development dashboard](http://127.0.0.1:5173/dashboard).
Use the same numeric host for API, browser and CORS settings. The socket
path includes `/api/v1` once. An empty development socket base leaves
delivery disabled. Use Ctrl+C to stop this Vite process. Coordinate core
shutdown separately with the development operator. Do not remove volumes.

Demo mode uses labeled browser fixtures. Its data and login behavior cannot
verify API access. Keep it off when checking real sessions. The compiled
release uses same-origin addresses and never requires the development server.
See [authentication](api-auth.md) for cookie, expiry and CSRF behavior.
