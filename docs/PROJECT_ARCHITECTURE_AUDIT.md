# Project Architecture Audit (Phase 1 — Read-Only)

**Audit Date:** 2026-12-09  
**Mode:** Read-only inspection. No files modified, created (outside `/docs/`), moved, renamed, or deleted.

---

## STEP A — Full Directory & File Inventory

### Hidden Root Entries
- `.env.example` (environment template), `.git/` (Git repository), `.gitignore`, `.prettierignore`, `.prettierrc`.
- Absent: `.github/`, `.vscode/`, `.env`, `Dockerfile`, `docker-compose.yml`.

### Directory Table (excluding `.git/`, `node_modules/`, `dist/`, `test-results/`)

| Path | Inferred Purpose | File Count | Status & Evidence |
| --- | --- | --- | --- |
| `.` | Root Vite + React + TS application, configs, docs | 16 | **Active** — `package.json`, `index.html`, `vite.config.ts`, `tsconfig*.json` |
| `./design-references` | Container for static HTML/MD UI prototypes | 0 (11 subdirs) | **Legacy/Reference** — excluded from build/lint via `eslint.config.js` & `.prettierignore` |
| `./design-references/ai-settings` | AI Provider Settings HTML prototypes | 2 | **Reference** — `sample 1.html`, `sample 2.html` |
| `./design-references/audit-logs` | Audit Logs HTML prototypes | 2 | **Reference** — `sample 1.html`, `sample 2.html` |
| `./design-references/dashboard` | Dashboard HTML prototypes | 3 | **Reference** — `sample 1.html`, `sample 2.html`, `sample-alt.html` |
| `./design-references/finding-detail` | Finding Detail HTML prototypes | 2 | **Reference** — `sample 1.html`, `sample 2.html` |
| `./design-references/findings` | Findings List HTML prototypes | 2 | **Reference** — `sample 1.html`, `sample 2.html` |
| `./design-references/live-scan` | Live Scan Monitoring HTML prototypes | 2 | **Reference** — `sample 1.html`, `sample 2.html` |
| `./design-references/login` | Login HTML prototypes | 2 | **Reference** — `sample 1.html`, `sample 2.html` |
| `./design-references/other-designs/obsidian-sentinel` | Design system tokens & specs | 2 | **Reference** — `Design 1.md`, `Design 2.md` |
| `./design-references/other-designs/retest-verification` | Retest & Verification HTML prototypes | 2 | **Reference** — `sample 1.html`, `sample 2.html` |
| `./design-references/project-registration/{details,scope,config}` | 3-step registration wizard HTML prototypes | 6 | **Reference** — 2 samples per step |
| `./design-references/projects` | Projects List HTML prototypes | 2 | **Reference** — `sample 1.html`, `sample 2.html` |
| `./design-references/reports` | Reports HTML prototypes | 2 | **Reference** — `sample 1.html`, `sample 2.html` |
| `./docs` | Architecture & restructuring documentation | 2 | **Active** — `ARCHITECTURE_AUDIT.md`, `RESTRUCTURING_REPORT.md` |
| `./public` | Static web assets served at `/` | 1 | **Active** — `favicon.svg` referenced by `index.html` |
| `./src` | React + TypeScript application source root | 3 | **Active** — `main.tsx`, `App.tsx`, `vite-env.d.ts` |
| `./src/app` | Router, providers, auth/role guards, error/404 pages | 5 | **Active** — imported by `src/App.tsx` |
| `./src/components/layout` | Persistent app shell (`AppShell`, `Sidebar`, `TopBar`) | 3 | **Active** — imported by `src/app/router.tsx` |
| `./src/components/shared` | Reusable security UI primitives (badges, dialogs, skeletons) | 9 | **Active** — imported across all 9 feature modules |
| `./src/components/ui` | shadcn/ui Radix primitives | 24 | **Mixed** — 20 active; 4 unused (`chart.tsx`, `progress.tsx`, `scroll-area.tsx`, `separator.tsx`) |
| `./src/features/ai-settings` | Head-only AI provider configuration screen | 2 | **Active** — lazy-loaded in `src/app/router.tsx` |
| `./src/features/assessments` | Live scan monitoring screen | 2 | **Active** — lazy-loaded in `src/app/router.tsx` |
| `./src/features/audit-logs` | Read-only audit log viewer + CSV export | 2 | **Active** — lazy-loaded in `src/app/router.tsx` |
| `./src/features/auth` | In-memory auth context, `useAuth`, `LoginPage` | 4 | **Active** — imported by `providers.tsx`, `router.tsx`, `protected-route.tsx` |
| `./src/features/dashboard` (+ `components/`, `hooks/`) | Security operations overview KPIs, chart, tables | 7 | **Active** — lazy-loaded in `src/app/router.tsx` |
| `./src/features/findings` (+ `components/`) | Findings TanStack Table + Finding Detail + Assign dialog | 5 | **Active** — lazy-loaded in `src/app/router.tsx` |
| `./src/features/projects` (+ `components/`, `hooks/`, `wizard/`) | Projects list, detail, RunScan gate, 4-step wizard | 14 | **Active** — lazy-loaded in `src/app/router.tsx` |
| `./src/features/reports` | Reports table, polling, preview card | 2 | **Active** — lazy-loaded in `src/app/router.tsx` |
| `./src/features/retesting` | Retest diff table, donut chart, Confirm Fix | 2 | **Active** — lazy-loaded in `src/app/router.tsx` |
| `./src/hooks` | `useDebounce.ts`, `useWebSocket.ts` | 2 | **Active** — imported by `ProjectsPage`, `FindingsPage`, `AuditLogsPage`, `LiveScanPage` |
| `./src/lib` | Axios client, auth session, formatters, query client/keys, Zod schemas, tests | 9 | **Active** — core shared utilities & 2 unit test files |
| `./src/mocks` | Demo dataset (`demo-data.ts`) and docs (`README.md`) | 2 | **Active (Demo)** — imported by `src/services/*.service.ts` & pages for `isDemo` |
| `./src/services` | Domain API service modules (`auth`, `projects`, `scans`, `findings`, `reports`, `ai`, `audit`) | 7 | **Active** — imported by feature hooks/pages |
| `./src/styles` | CSS tokens (`tokens.css`) and Tailwind v4 entry (`index.css`) | 2 | **Active** — imported by `src/main.tsx` |
| `./src/types` | Domain TypeScript interfaces & `WebSocketScanEvent` | 1 | **Active** — imported across `src/` |
| `./tests/e2e` | Playwright end-to-end smoke tests | 1 | **Active** — `smoke.spec.ts` |

---

## STEP B — Stack Detection (Evidence-Based)

- **Frontend Entry Points:** `index.html` → `src/main.tsx` → `src/App.tsx` → `src/app/providers.tsx` + `src/app/router.tsx`.
- **Backend Entry Points:** **None.** No `backend/`, Python files, FastAPI app, or `requirements.txt` exist.
- **API Clients / Service Modules:**
  - HTTP client: `src/lib/api-client.ts` (Axios instance reading `import.meta.env.VITE_API_BASE_URL || '/api'`, Bearer token request interceptor, 401 `clearSession()` response interceptor).
  - Domain services: `src/services/{ai,audit,auth,findings,projects,reports,scans}.service.ts`.
  - WebSocket client: `src/hooks/useWebSocket.ts` (reads `import.meta.env.VITE_WS_URL`, exponential backoff reconnect, validates `WebSocketScanEvent`).
- **Database Code & Migrations:** **None.** No PostgreSQL, SQLAlchemy, or Alembic files exist.
- **Scanner / Crawl / Recon Modules:** **None (UI metadata only).** `src/features/projects/wizard/scanner-modules.ts` defines display labels/groups (`nmap`, `httpx`, `whatweb`, `zap`, `nuclei`, `semgrep`, `gitleaks`, `bandit`, `trivy`, `dependency-check`, `testssl`, `lynis`, `zap-api`, `openapi-tests`) for UI toggles; no scanner execution exists.
- **AI/LLM Provider Integrations:** **None (UI config & advisory display only).** `src/services/ai.service.ts` and `src/features/ai-settings/AiSettingsPage.tsx` configure `gemini | groq | openrouter | ollama` against `/ai/config`; `src/features/findings/FindingDetailPage.tsx` renders advisory `AiFindingAnalysis` from `/findings/:id/ai-analysis`.
- **Auth & Authorization Code:**
  - `src/lib/auth-session.ts` (in-memory token/user store)
  - `src/services/auth.service.ts` (`login`, `getMe`, `logout`)
  - `src/features/auth/{auth-context.tsx,useAuth.ts,LoginPage.tsx}`
  - `src/app/protected-route.tsx` (unauthenticated redirect to `/login`; `requiredRole="head"` → 403 `ForbiddenView`)
  - `src/components/layout/Sidebar.tsx` (hides `AI Settings` unless `role === 'head'`)
  - `src/features/projects/components/RunScanButton.tsx` & `src/features/dashboard/components/AuthorizedProjectsTable.tsx` (disables scan launch unless `role === 'head'` and `scopeApproved`)
- **Env Config Files & Variables:** `.env.example` declares `VITE_API_BASE_URL=`, `VITE_WS_URL=`, `VITE_DEMO_MODE=false`. Typed in `src/vite-env.d.ts`. Read in `src/lib/api-client.ts`, `src/hooks/useWebSocket.ts`, `src/services/reports.service.ts`, `src/mocks/demo-data.ts`, `src/components/layout/TopBar.tsx`.
- **Test Infrastructure:**
  - Unit tests: Vitest (`vitest.config.ts`) → `src/lib/formatters.test.ts`, `src/lib/zod-schemas.test.ts`.
  - E2E tests: Playwright (`playwright.config.ts`) → `tests/e2e/smoke.spec.ts`.
- **CI/CD Workflows:** **None.** `.github/workflows/` does not exist.
- **Docker / Deployment Files:** **None.** No `Dockerfile`, `docker-compose.yml`, `nginx.conf`, or `infrastructure/` exist.
- **Static Design References:** 29 files in `design-references/` (27 `.html` prototypes + `Design 1.md` and `Design 2.md`).

---

## STEP D — Configuration Audit

| File | Key Settings | Inconsistencies / Notes |
| --- | --- | --- |
| `package.json` | React `^19.3.1`, TS `~6.0.3`, Vite `^8.4.0`, Tailwind `^4.3.5`, ESLint `^10.15.0`, Prettier `^3.10.2`, Vitest, Playwright | Lists unused runtime deps: `@fontsource-variable/geist`, `clsx`, `tailwind-merge`, `framer-motion`, `next-themes`. |
| `package-lock.json` | `lockfileVersion: 3`, 557 packages | Synchronized with `package.json`. |
| `vite.config.ts` | `@vitejs/plugin-react`, `@tailwindcss/vite`, `resolve.alias['@'] = path.resolve(import.meta.dirname, './src')` | Clean; no `postcss.config.js` / `tailwind.config.js` needed for Tailwind v4 Vite plugin. |
| `vitest.config.ts` | `resolve.alias['@']` matches `vite.config.ts`; `test.include: ['src/**/*.test.{ts,tsx}']` | Uses `vitest/config`; synchronized with Vite alias. |
| `tsconfig.json` | References `tsconfig.app.json` & `tsconfig.node.json`; `paths: { "@/*": ["./src/*"] }` | `baseUrl` omitted cleanly for TS 6.0. |
| `tsconfig.app.json` | `strict: true`, `target: es2023`, `moduleResolution: bundler`, `jsx: react-jsx`, `types: ["vite/client"]`, `paths: { "@/*": ["./src/*"] }`, `include: ["src"]` | Synchronized with `vite.config.ts`. |
| `tsconfig.node.json` | `module: nodenext`, `types: ["node"]`, `include: ["vite.config.ts"]` | Does not include `vitest.config.ts` or `playwright.config.ts`. |
| `playwright.config.ts` | `testDir: './tests/e2e'`, `baseURL: 'http://127.0.0.1:4173'`, `executablePath: '/usr/bin/chromium'`, `webServer` runs `VITE_DEMO_MODE=true npm run dev` | Hardcoded `/usr/bin/chromium` path may fail on macOS/Windows or CI runners without system Chromium at that path. |
| `eslint.config.js` | Flat config (`js.recommended`, `tseslint.recommended`, `reactHooks`, `reactRefresh`, `prettierConfig`), ignores `dist`, `design-references`, `test-results`, `playwright-report` | Disables `react-hooks/incompatible-library` globally and `react-refresh/only-export-components` on `ui/`, `auth-context.tsx`, `wizard-context.tsx`. |
| `.prettierrc` / `.prettierignore` | `semi: false`, `singleQuote: true`, `printWidth: 100`; ignores `dist`, `node_modules`, `design-references`, `test-results`, `playwright-report` | Consistent with ESLint Prettier config. |
| `components.json` | `style: radix-nova`, `baseColor: slate`, `css: src/styles/index.css`, `iconLibrary: lucide`, aliases `@/*` | Matches `src/` structure; moving to `frontend/` will require updating `css` path or running from `frontend/`. |
| `.env.example` | `VITE_API_BASE_URL=`, `VITE_WS_URL=`, `VITE_DEMO_MODE=false` | Safe, empty secrets. |

---

## STEP E — Target vs. Current Gap Summary

1. **Frontend Root Relocation (`/` → `frontend/`):** Existing React app (`src/`, `public/`, `index.html`, `package.json`, `package-lock.json`, `vite.config.ts`, `vitest.config.ts`, `tsconfig*.json`, `eslint.config.js`, `components.json`, `.prettierrc`, `.prettierignore`, `tests/e2e/`) currently sits at repo root and must **move** into `frontend/` (with `tsconfig.node.json`, `playwright.config.ts`, `.gitignore`, and `README.md` **config-edited** accordingly).
2. **Missing Platform Services (Create):** `backend/`, `scanner-engine/`, `ai-engine/`, `shared/`, `infrastructure/`, `scripts/`, `.github/workflows/`, `docker-compose.yml`, and `SECURITY.md` do not exist yet (new service scaffolds/contracts to **create**).
3. **Preserved Root Folders:** `design-references/` (29 files) and `docs/` stay at repo root.

