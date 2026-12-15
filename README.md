# AI-Powered Offensive Website Security Assessment — Frontend

Authorized security operations frontend for managing deployed web application targets, approving testing scope, monitoring isolated container scans, triaging normalized findings with advisory AI analysis, and verifying remediation.

> **Security Model:** AI is strictly an **analysis and reporting layer** (`AI-assisted · advisory, not authoritative`), never the scanning engine. All vulnerability confirmation comes from backend scanner evidence.

## Tech Stack

- **Core:** React 19, TypeScript, Vite 8
- **Styling & UI:** Tailwind CSS v4 (`@tailwindcss/vite`), shadcn/ui (Radix), Lucide React, Framer Motion
- **Routing & State:** React Router v6/v7 (`react-router-dom`), TanStack Query v5, TanStack Table v8
- **Forms & Validation:** React Hook Form, Zod, `@hookform/resolvers`
- **Charts & HTTP:** Recharts, Axios, `date-fns`, Sonner

## Folder Structure

```text
├── design-references/ # Static HTML prototypes & design-system docs (Design 1 & Design 2)
├── docs/              # Architecture audit & project documentation
├── public/            # Static public assets (favicon.svg)
├── src/
│   ├── app/           # Providers, ErrorBoundary, ProtectedRoute, NotFoundPage, AppRouter (lazy routes)
│   ├── components/
│   │   ├── layout/    # AppShell, Sidebar (collapses <1024px), TopBar
│   │   ├── shared/    # SeverityBadge, StatusPill, ConfidenceBadge, AiAdvisoryLabel, ConfirmDialog, etc.
│   │   └── ui/        # shadcn/ui primitives
│   ├── features/      # auth, dashboard, projects (+ 4-step wizard), assessments, findings, reports, retesting, ai-settings, audit-logs
│   ├── hooks/         # useWebSocket, useDebounce
│   ├── lib/           # api-client, auth-session, query-client, query-keys, zod-schemas, formatters
│   ├── mocks/         # demo-data.ts, README.md (VITE_DEMO_MODE=true only)
│   ├── services/      # Isolated API service layer (auth, projects, scans, findings, reports, ai, audit)
│   ├── styles/        # tokens.css, index.css
│   └── types/         # domain.ts (backend entity contracts + WebSocketScanEvent envelope)
└── tests/e2e/         # Playwright smoke test
```

## Environment Variables

Copy `.env.example` to `.env`:

```env
VITE_API_BASE_URL=
VITE_WS_URL=
VITE_DEMO_MODE=false
```

- `VITE_API_BASE_URL`: Base URL for the backend REST API (defaults to `/api` when unset).
- `VITE_WS_URL`: WebSocket endpoint for live scan telemetry (`scan.stage`, `scan.log`, `scan.finding`, `scan.completed`).
- `VITE_DEMO_MODE`: Set to `'true'` to enable offline demonstration data with visible red `DEMO` badges.

## Enabling DEMO Mode vs Real Backend

- **DEMO Mode:** Set `VITE_DEMO_MODE=true` in `.env` and run `npm run dev`. Every mock-backed surface renders a red `DEMO` badge.
- **Real Backend:** Set `VITE_DEMO_MODE=false`, configure `VITE_API_BASE_URL` and `VITE_WS_URL`, and run `npm run dev` or `npm run build`. Services call `apiClient` (Axios) directly with zero mock fallback.

## Scripts

```bash
npm run dev          # Start Vite dev server
npm run build        # Typecheck (tsc -b) + production bundle
npx tsc --noEmit     # Strict TypeScript check
npx eslint . --max-warnings=0
npx prettier --check .
npm test             # Run Vitest unit tests
npm run test:e2e     # Run Playwright smoke test
```

## What Is NOT Implemented

- Backend REST APIs, authentication/JWT issuer, and PostgreSQL persistence
- Docker/Kali controller orchestration or scanner execution containers
- Automated exploitation or autonomous PoC verification


## O7 Verification Gates

See [CONTRIBUTING.md](CONTRIBUTING.md) and `.github/workflows/ci.yml` for the full CI/local gate commands:
- Backend unit: `cd backend && uv run pytest tests/unit -v`
- Backend integration: `cd backend && uv run pytest -m integration -v`
- Frontend demo E2E: `cd frontend && npx playwright test --project=demo`
- Frontend real-backend E2E: `cd frontend && E2E_LIVE_URL=http://127.0.0.1:5173 npx playwright test --project=integration`
