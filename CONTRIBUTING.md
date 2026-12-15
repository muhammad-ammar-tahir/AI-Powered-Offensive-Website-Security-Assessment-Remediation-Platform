# Contributing & Verification Gates

## O7 Release Gate (Required Before Merge)

All unit **and** integration gates must pass before merging:

### 1. Backend Unit, Lint & Typecheck
```bash
cd backend
uv run ruff check app tests
uv run mypy app tests
uv run pytest tests/unit -v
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

