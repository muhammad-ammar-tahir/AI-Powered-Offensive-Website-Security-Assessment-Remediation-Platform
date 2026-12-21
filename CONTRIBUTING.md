# Contributing & Verification Gates

## Phase 01 disposable verification

From `backend/`, use `uv run --frozen python -m scripts.verify_test --preflight`
for configuration checks alone. Use `uv run --frozen python -m scripts.verify_test`
for the same checks followed by the disposable backend baseline. The latter
requires a local Docker socket, Compose v2 with `--wait`, and free loopback ports
55432 and 56379. Stop on an occupied port. Leave existing services alone.

The runner renders `tests/test.env.example` into private temporary storage.
It does not replace `.env.test`. It starts only PostgreSQL and Redis under
a random project name with tmpfs storage, migrates to head, checks identity
and logical databases, runs the Celery health task and then the unit, honesty
and WebSocket tests. It reports counts and test identifiers without raw logs.
Unexpected skips fail this baseline. The teardown targets only that project.

If interrupted before teardown, use the exact printed project name and same
local Docker socket. From `backend/`, replace the placeholder below only after
confirming the project belongs to that run. The placeholder passwords only
allow Compose to parse the manifest during teardown.

```bash
POSTGRES_PASSWORD=unused REDIS_PASSWORD=unused docker compose --env-file /dev/null \
  -p '<printed-aegis_test_project>' -f tests/compose.test.yaml down --timeout 10
```

The O7 privileged integration job requires explicit workflow dispatch.
A successful Phase 01 baseline does not satisfy the O7 release gate.

## O7 Release Gate (Required Before Merge)

All unit **and** integration gates must pass before merging:

### 1. Backend Unit, Lint & Typecheck
```bash
cd backend
uv run ruff check app tests
uv run mypy app tests
uv run --frozen python -m scripts.verify_test
```

### 2. Backend Integration Gate (Real Postgres, Redis, Celery Worker, Docker, nftables)
```bash
cd backend
uv run pytest -m integration -v
```
> Requires Docker daemon access (`docker` group or root) and `nft` for real container/egress tests.

### 3. Frontend Unit, Build & Demo E2E
```bash
cd frontend
npx tsc --noEmit
npm run lint
npm run build
npm test
npx playwright test --project=demo
```

### 4. Frontend Real-Backend Integration E2E (O7)
With Postgres, Redis, backend (`:8000`), Celery worker, supervisor, firewall, and frontend (`:5173`) running:
```bash
cd frontend
E2E_LIVE_URL=http://127.0.0.1:5173 \
E2E_API_BASE_URL=http://127.0.0.1:8000/api/v1 \
npx playwright test --project=integration
```

