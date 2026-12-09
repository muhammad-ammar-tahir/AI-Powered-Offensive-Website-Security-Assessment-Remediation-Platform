# Technical Debt Report (Phase 1 — Read-Only)

Issues are ranked **Critical / High / Medium / Low** with verified file paths from the repository.

---

## Critical

*None observed in the current frontend codebase* (no exposed API keys, no `localStorage` token storage, no automated exploit logic, and `tsc --noEmit` + `eslint --max-warnings=0` pass).

---

## High

1. **Auth Session Lost on Browser Refresh (`authService.getMe()` Unused)**
   - **Files:** `src/lib/auth-session.ts`, `src/features/auth/auth-context.tsx`, `src/services/auth.service.ts`
   - **Detail:** `authSession` stores `accessToken` and `currentUser` strictly in JS memory. While this prevents `localStorage` token exposure, `AuthProvider` never calls `authService.getMe()` on mount, so any browser refresh (F5) or deep-link navigation clears the session and forces a redirect to `/login`.
   - **Impact:** Breaks deep-linking and page reloads in real backend deployments using `httpOnly` refresh/session cookies.

2. **Hardcoded Demo Entity IDs in Production Router & Feature Fallbacks**
   - **Files:** `src/app/router.tsx` (`Navigate to="/scans/scn-8492"`), `src/features/reports/ReportsPage.tsx` (`useState('prj-auth-gw')`), `src/features/retesting/RetestPage.tsx` (`?? 'prj-auth-gw'`)
   - **Detail:** Even when `VITE_DEMO_MODE=false`, navigating to `/scans` redirects to a nonexistent demo ID `scn-8492`, and `ReportsPage` / `RetestPage` fall back to `prj-auth-gw`.
   - **Impact:** Produces 404/error states against a real FastAPI backend.

3. **No Backend, Scanner Engine, AI Engine, or CI/CD Pipelines**
   - **Files:** Repo root (missing `backend/`, `scanner-engine/`, `ai-engine/`, `shared/`, `infrastructure/`, `.github/workflows/`, `docker-compose.yml`).
   - **Detail:** All API services (`src/services/*.service.ts`) target endpoints that do not yet exist in the repo, and `playwright.config.ts` hardcodes `/usr/bin/chromium` (non-portable across OS/CI).

---

## Medium

4. **Unused Dependencies in `package.json`**
   - **File:** `package.json`
   - **Detail:** `@fontsource-variable/geist`, `framer-motion`, `next-themes`, `clsx`, and `tailwind-merge` are listed in `dependencies` but never imported in `src/` (`src/lib/utils.ts` uses `cn` instead of `clsx`+`tailwind-merge`; `src/components/ui/sonner.tsx` was updated to hardcode `theme="dark"`).

5. **Unused shadcn/ui Primitives**
   - **Files:** `src/components/ui/chart.tsx`, `src/components/ui/progress.tsx`, `src/components/ui/scroll-area.tsx`, `src/components/ui/separator.tsx`
   - **Detail:** Generated during initial `shadcn add` but unused; screens render Recharts directly or custom progress bars.

6. **Duplicated Status Pill & Severity Styling Across Tables**
   - **Files:** `src/features/dashboard/components/AuthorizedProjectsTable.tsx`, `src/features/findings/components/FindingsTable.tsx`, `src/features/findings/FindingDetailPage.tsx`, `src/features/reports/ReportsPage.tsx`, `src/features/audit-logs/AuditLogsPage.tsx`
   - **Detail:** `StatusPill.tsx` only handles scan job statuses (`running | queued | completed | failed | aborted`), while project, finding, report, and audit statuses duplicate inline `Badge` style maps.

7. **Missing `AiProviderConfig.baseUrl` Field in Domain Contract**
   - **Files:** `src/types/domain.ts`, `src/features/ai-settings/AiSettingsPage.tsx`, `src/services/ai.service.ts`
   - **Detail:** `SaveAiConfigInput` accepts `baseUrl?: string` for Ollama, but `AiProviderConfig` lacks `baseUrl?: string`, so `AiSettingsPage.tsx` hardcodes `useState('http://localhost:11434')` and cannot hydrate saved Ollama URLs from backend responses.

8. **Vendor Bundle Chunk Size Warning (`> 500 kB`)**
   - **Files:** `vite.config.ts`, `src/app/router.tsx`
   - **Detail:** `npm run build` outputs `dist/assets/index-*.js` at `681.61 kB` (`217.47 kB` gzip) because React, TanStack Query/Table, and Radix share a single entry chunk.

9. **Demo Logic Coupled Inside Production Service Modules**
   - **Files:** `src/services/{ai,audit,auth,findings,projects,reports,scans}.service.ts`
   - **Detail:** Every service branches on `if (isDemo)` and imports `src/mocks/demo-data.ts` directly rather than using a clean adapter/MSW boundary.

---

## Low

10. **Minimal Test Coverage Across Interactive Flows**
    - **Files:** `src/lib/formatters.test.ts`, `src/lib/zod-schemas.test.ts`, `tests/e2e/smoke.spec.ts`
    - **Detail:** Only 7 unit tests (utilities/schemas) and 2 E2E smoke tests exist. No component/integration tests cover `ConfirmDialog`, `AiSettingsPage` write-once key clearing, `Step3Config` active/deep gate, `Step4Review`, `LiveScanPage` WebSocket fallback, or Developer 403 role gating.

11. **Mixed File Naming Conventions & Hardcoded Owner List**
    - **Files:** `src/features/projects/wizard/Step1Details.tsx` (`OWNER_OPTIONS` hardcoded), `src/features/auth/auth-context.tsx` vs `src/features/auth/useAuth.ts` (kebab-case vs camelCase).

12. **`tsconfig.node.json` Scope**
    - **File:** `tsconfig.node.json`
    - **Detail:** `include` only covers `vite.config.ts`, omitting `vitest.config.ts` and `playwright.config.ts` from Node-side TypeScript project references.

