# Migration Plan (Phase 1 Output)

Each step is ordered so that the application remains runnable and verifiable (`npm run build`, `npm run lint`, `npm test`) after every step.

---

### Step 1 — Relocate Frontend Application into `frontend/`
- **Action:** Move all React/Vite files (`src/`, `public/`, `tests/`, `index.html`, `package.json`, `package-lock.json`, `vite.config.ts`, `vitest.config.ts`, `tsconfig*.json`, `eslint.config.js`, `playwright.config.ts`, `components.json`, `.prettierrc`, `.prettierignore`) into `frontend/`.
- **Files Affected:** All files currently at repo root except `.git/`, `.gitignore`, `.env.example`, `README.md`, `design-references/`, and `docs/`.
- **Imports / Configs to Update:**
  - Inside `frontend/`, `@/*` → `./src/*` remains intact because `tsconfig.json`, `tsconfig.app.json`, `vite.config.ts`, `vitest.config.ts`, and `components.json` are all relative to `frontend/`.
  - Update `frontend/eslint.config.js` and `frontend/.prettierignore` (remove root `design-references` ignore or keep `dist`, `test-results`, `playwright-report`).
  - Update `frontend/tsconfig.node.json` `include` to `["vite.config.ts", "vitest.config.ts", "playwright.config.ts"]`.
  - Update `.gitignore` for `frontend/node_modules/`, `frontend/dist/`, `frontend/test-results/`, `frontend/playwright-report/`.
- **Risk Level:** Medium (moving root files changes working directory for npm scripts).
- **Verification:** `cd frontend && npm ci && npm run build && npm run lint && npm test`.
- **Rollback Note:** `git mv frontend/* .` (and dotfiles) restores the root layout immediately.

---

### Step 2 — Repair Frontend Technical Debt & Hardcoded Demo Fallbacks
- **Action:**
  1. Remove hardcoded demo IDs (`scn-8492` in `frontend/src/app/router.tsx`, `prj-auth-gw` in `ReportsPage.tsx` and `RetestPage.tsx`).
  2. Add `baseUrl?: string` to `AiProviderConfig` in `frontend/src/types/domain.ts` and hydrate it in `AiSettingsPage.tsx`.
  3. Add session bootstrap (`authService.getMe()` on mount when not in demo mode) in `frontend/src/features/auth/auth-context.tsx`.
  4. Make `frontend/playwright.config.ts` Chromium path conditional (`process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || undefined`) for CI portability.
- **Files Affected:** `frontend/src/app/router.tsx`, `frontend/src/features/reports/ReportsPage.tsx`, `frontend/src/features/retesting/RetestPage.tsx`, `frontend/src/types/domain.ts`, `frontend/src/features/ai-settings/AiSettingsPage.tsx`, `frontend/src/features/auth/auth-context.tsx`, `frontend/playwright.config.ts`.
- **Imports / Configs to Update:** None (internal types/hooks only).
- **Risk Level:** Low.
- **Verification:** `cd frontend && npm run build && npm run lint && npm test && npm run test:e2e`.
- **Rollback Note:** `git checkout -- frontend/src/ frontend/playwright.config.ts`.

---

### Step 3 — Prune Unused Dependencies & Unused UI Primitives (Optional Cleanup)
- **Action:** Remove unused packages from `frontend/package.json` (`@fontsource-variable/geist`, `next-themes`, `clsx`, `tailwind-merge`, or migrate `utils.ts` to `clsx`+`tailwind-merge` and drop `cn`), and remove unreferenced `frontend/src/components/ui/{chart,progress,scroll-area,separator}.tsx` if not planned for immediate use.
- **Files Affected:** `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/components/ui/{chart,progress,scroll-area,separator}.tsx`.
- **Imports / Configs to Update:** None (verified 0 incoming references in `src/`).
- **Risk Level:** Low.
- **Verification:** `cd frontend && npm run build && npm run lint && npm test`.
- **Rollback Note:** Restore `package.json` / `package-lock.json` and removed `ui/*.tsx` via `git checkout`.

---

### Step 4 — Create Shared Contracts & Security Documentation (`shared/`, `SECURITY.md`)
- **Action:** Create `shared/contracts/` documenting the OpenAPI/Pydantic & `WebSocketScanEvent` contract matching `frontend/src/types/domain.ts`, plus `SECURITY.md` at repo root.
- **Files Affected:** `shared/contracts/README.md`, `shared/contracts/ws-events.schema.json`, `SECURITY.md`.
- **Imports / Configs to Update:** None.
- **Risk Level:** Low (additive only).
- **Verification:** Frontend build & tests remain unaffected (`cd frontend && npm run build && npm test`).
- **Rollback Note:** Delete `shared/` and `SECURITY.md`.

---

### Step 5 — Scaffold FastAPI Backend (`backend/`)
- **Action:** Create `backend/` with FastAPI (`app/main.py`, `app/api/v1/`, `app/core/`, `app/models/`, `app/schemas/`, `app/repositories/`, `app/services/`, `app/middleware/`, `app/dependencies/`, `migrations/`, `tests/`, `requirements.txt`).
- **Files Affected:** New files under `backend/` + `.env.example` (add backend DB/JWT env keys, empty values).
- **Imports / Configs to Update:** Configure Vite dev proxy (`/api` → `http://localhost:8000`) in `frontend/vite.config.ts` if desired for local dev.
- **Risk Level:** Medium (additive service; must align Pydantic schemas 1:1 with `frontend/src/types/domain.ts`).
- **Verification:** `cd backend && pytest` + `cd frontend && npm run build`.
- **Rollback Note:** Remove `backend/` directory and revert `frontend/vite.config.ts` proxy if added.

---

### Step 6 — Scaffold Isolated Scanner Engine & AI Engine (`scanner-engine/`, `ai-engine/`)
- **Action:** Create `scanner-engine/` (scope validation, normalized module wrappers, evidence redaction, job runner) and `ai-engine/` (advisory-only provider adapters, prompt templates, redacted input schemas).
- **Files Affected:** New files under `scanner-engine/` and `ai-engine/`.
- **Imports / Configs to Update:** Backend service clients import/invoke `scanner-engine` and `ai-engine` interfaces cleanly without exposing keys or raw scanner shells to `frontend/`.
- **Risk Level:** Medium.
- **Verification:** `pytest` suites in `scanner-engine/tests/` and `ai-engine/tests/`.
- **Rollback Note:** Remove `scanner-engine/` and `ai-engine/`.

---

### Step 7 — Add Infrastructure, Docker Compose, Scripts & CI Workflows
- **Action:** Create `infrastructure/{docker,nginx,deployment}/`, `docker-compose.yml`, `scripts/`, `.github/workflows/ci.yml`, and update root `README.md`.
- **Files Affected:** `docker-compose.yml`, `infrastructure/`, `scripts/`, `.github/workflows/ci.yml`, `README.md`.
- **Imports / Configs to Update:** Ensure CI workflow sets working directory `frontend/` for Node/Playwright jobs and `backend/` for pytest jobs.
- **Risk Level:** Low.
- **Verification:** `docker compose config`, `cd frontend && npm run build && npm run lint && npm test`.
- **Rollback Note:** Remove `infrastructure/`, `docker-compose.yml`, `scripts/`, `.github/workflows/`.

