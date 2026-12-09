# Architecture Audit — AI-Powered Offensive Website Security Assessment Platform

**Audit Date:** 2026-12-09  
**Scope:** Complete repository inspection (Phase 1 — read-only audit; no source or configuration files modified).

---

## 1. Existing Architecture

### 1.1 Repository Root & Frontend Application Root

- **Repository Root & Frontend Root:** Both reside at the workspace root (`package.json`, `index.html`, `vite.config.ts`, `src/`). There is no monorepo or separate `frontend/` subfolder.
- **Static Design Reference Archive:** `ai_frontend_Design_refrences/` (27 static HTML prototypes across 14 screen folders + `obsidian_sentinel/Design 1.md` and `Design 2.md`) sits at the repository root alongside the React application.

### 1.2 Directory Structure Summary

- `src/app/` — Application bootstrap (`providers.tsx`, `router.tsx`, `error-boundary.tsx`, `protected-route.tsx`, `not-found.tsx`).
- `src/components/`
  - `layout/` — `AppShell.tsx`, `Sidebar.tsx`, `TopBar.tsx`.
  - `shared/` — 9 domain-agnostic/reusable security primitives (`AiAdvisoryLabel.tsx`, `ConfidenceBadge.tsx`, `ConfirmDialog.tsx`, `CopyableId.tsx`, `EmptyState.tsx`, `LoadingSkeleton.tsx`, `PageHeader.tsx`, `SeverityBadge.tsx`, `StatusPill.tsx`).
  - `ui/` — 24 shadcn/ui Radix primitives (`alert-dialog`, `avatar`, `badge`, `breadcrumb`, `button`, `card`, `chart`, `checkbox`, `dialog`, `dropdown-menu`, `input`, `label`, `progress`, `radio-group`, `scroll-area`, `select`, `separator`, `skeleton`, `sonner`, `switch`, `table`, `tabs`, `textarea`, `tooltip`).
- `src/features/` — 9 feature modules:
  - `auth/` (`LoginPage.tsx`, `auth-context.tsx`, `useAuth.ts`, `index.ts`)
  - `dashboard/` (`DashboardPage.tsx`, `components/`, `hooks/useDashboardData.ts`, `index.ts`)
  - `projects/` (`ProjectsPage.tsx`, `ProjectDetailPage.tsx`, `components/`, `hooks/useProjectsData.ts`, `wizard/`, `index.ts`)
  - `assessments/` (`LiveScanPage.tsx`, `index.ts`)
  - `findings/` (`FindingsPage.tsx`, `FindingDetailPage.tsx`, `components/`, `index.ts`)
  - `reports/` (`ReportsPage.tsx`, `index.ts`)
  - `retesting/` (`RetestPage.tsx`, `index.ts`)
  - `ai-settings/` (`AiSettingsPage.tsx`, `index.ts`)
  - `audit-logs/` (`AuditLogsPage.tsx`, `index.ts`)
- `src/hooks/` — `useDebounce.ts`, `useWebSocket.ts`.
- `src/lib/` — `api-client.ts`, `formatters.ts`, `formatters.test.ts`, `query-client.ts`, `query-keys.ts`, `utils.ts`, `zod-schemas.ts`, `zod-schemas.test.ts`.
- `src/services/` — `ai.service.ts`, `audit.service.ts`, `auth.service.ts`, `findings.service.ts`, `projects.service.ts`, `reports.service.ts`, `scans.service.ts`.
- `src/mocks/` — `demo-data.ts`, `README.md`.
- `src/styles/` — `tokens.css`, `index.css`.
- `src/types/` — `domain.ts`.
- `src/assets/` & `public/` — Vite template assets (`hero.png`, `react.svg`, `vite.svg`, `favicon.svg`, `icons.svg`).
- `tests/e2e/` — Playwright smoke test (`smoke.spec.ts`).

### 1.3 Configuration & Path Aliases

- **Path Alias:** `@/*` → `./src/*` configured in `tsconfig.json`, `tsconfig.app.json`, `vite.config.ts`, `vitest.config.ts`, and `components.json`. All `src/` imports consistently use `@/` (with barrel `index.ts` files using relative `./` re-exports).
- **Tailwind CSS v4:** Integrated via `@tailwindcss/vite` in `vite.config.ts` and `@import 'tailwindcss';` in `src/styles/index.css`. `postcss.config.js` and `tailwind.config.js` are intentionally absent (not used by Tailwind v4 Vite plugin).
- **ESLint & Prettier:** Flat config in `eslint.config.js` (`@eslint/js`, `typescript-eslint`, `react-hooks`, `react-refresh`, `eslint-config-prettier`) and `.prettierrc` / `.prettierignore`.
- **Tests:** Vitest (`vitest.config.ts`, `include: ['src/**/*.test.{ts,tsx}']`) and Playwright (`playwright.config.ts`, `testDir: './tests/e2e'`).

---

## 2. Current Frontend Entry Point

1. `index.html` loads `/src/main.tsx` with `<html lang="en" class="dark">`.
2. `src/main.tsx` imports `./styles/index.css` and mounts `<App />` (`src/App.tsx`) inside `<StrictMode>`.
3. `src/App.tsx` composes `<Providers>` (`src/app/providers.tsx`: `ErrorBoundary` → `QueryClientProvider` → `AuthProvider` → `TooltipProvider` + `Toaster` + `ReactQueryDevtools`) and `<AppRouter />` (`src/app/router.tsx`).
4. `src/app/router.tsx` exposes `/login` publicly and gates all operational routes behind `<ProtectedRoute />` + `<AppShell />`, with `/ai-settings` additionally gated by `<ProtectedRoute requiredRole="head" />`.

---

## 3. Existing Technology Stack

| Layer                 | Technology / Package                                  | Version (`package.json`)                   |
| --------------------- | ----------------------------------------------------- | ------------------------------------------ |
| UI Runtime            | React / React DOM                                     | `^19.3.1`                                  |
| Language              | TypeScript                                            | `~6.0.3`                                   |
| Build Tool            | Vite + `@vitejs/plugin-react`                         | `^8.4.0` / `^6.3.0`                        |
| Styling               | Tailwind CSS + `@tailwindcss/vite` + `tw-animate-css` | `^4.3.5` / `^4.3.5` / `^1.4.0`             |
| Component Kit         | `shadcn` (`radix-nova`) + `radix-ui` + `lucide-react` | `^4.24.1` / `^1.8.2` / `^1.88.0`           |
| Routing               | `react-router-dom`                                    | `^7.18.7`                                  |
| Server State & Tables | `@tanstack/react-query` + `@tanstack/react-table`     | `^5.108.5` / `^8`                          |
| Forms & Validation    | `react-hook-form` + `zod` + `@hookform/resolvers`     | `^7.92.0` / `^4.6.7` / `^7.0.12`           |
| HTTP & Charts         | `axios` + `recharts` + `date-fns` + `sonner`          | `^1.22.0` / `^3.8.0` / `^4.4.0` / `^2.0.8` |
| Testing               | `vitest` + `@playwright/test`                         | devDependencies                            |
| Linting / Formatting  | `eslint` + `typescript-eslint` + `prettier`           | `^10.15.0` / `^8.73.0` / `^3.10.2`         |

---

## 4. Problems Identified

### 4.1 Circular Dependency

- **`src/services/auth.service.ts` ↔ `src/lib/api-client.ts`:** `api-client.ts` imports `authService` (for attaching the Bearer token and triggering `logout()` on `401`), while `auth.service.ts` imports `apiClient` (for `login` and `getMe`). This cycle should be broken by extracting token/session state into a lightweight store/module (e.g. `src/lib/auth-session.ts`) or injecting the unauthorized callback into `apiClient`.

### 4.2 Stale Ignore Rules & Misplaced Reference Archive

- **Renamed Reference Folder:** The static HTML reference folder was renamed to `ai_frontend_Design_refrences/` (mixed case + typo `refrences`), but `eslint.config.js` and `.prettierignore` still ignore the old name `ai_security_assessment_platform_frontend`.
- **Recommendation:** Move or rename `ai_frontend_Design_refrences/` to `docs/design-references/` (or update ignore files to `ai_frontend_Design_refrences/`) so linting/formatting never scan reference HTML files.

### 4.3 Unused Files, Assets & Dependencies

- **Unused Vite Template Assets:** `src/assets/hero.png`, `src/assets/react.svg`, `src/assets/vite.svg`, and `public/icons.svg` have zero references in `src/` or `index.html`.
- **Unused shadcn/ui Primitives:** `src/components/ui/chart.tsx`, `progress.tsx`, `scroll-area.tsx`, and `separator.tsx` are not imported anywhere (for example, `FindingsBySeverityCard` and `RetestPage` use Recharts directly, and `LiveScanPage` uses a custom Tailwind progress bar).
- **Unused/Redundant Dependencies in `package.json`:**
  - `@fontsource-variable/geist` — unused; `src/styles/index.css` loads `Inter` and `JetBrains Mono` from Google Fonts.
  - `framer-motion` — installed per initial stack spec, not currently imported by any component.
  - `clsx` and `tailwind-merge` — `src/lib/utils.ts` re-exports `cn` from the `cn` package rather than using `clsx` + `tailwind-merge` directly.
  - `next-themes` — only referenced in `src/components/ui/sonner.tsx` (`useTheme()`), even though the app is permanently `.dark` with no `ThemeProvider`.
- **14 Leftover `.gitkeep` Files:** Present in populated directories (`src/components/layout/.gitkeep`, `src/components/shared/.gitkeep`, `src/features/*/.gitkeep`, `src/hooks/.gitkeep`, `src/mocks/.gitkeep`, `src/types/.gitkeep`).

### 4.4 Build & Runtime Configuration Issues

- **Vite 8 `__dirname` Warning:** `vite.config.ts` and `vitest.config.ts` use `__dirname`, triggering Vite 8's warning (`Use import.meta.dirname instead`).
- **Eager Route Bundling:** `src/app/router.tsx` statically imports all 11 feature pages, producing a single `1,340.16 kB` JS bundle (`> 500 kB` chunk warning). Route-level `React.lazy()` + `<Suspense>` would split vendor/chart/table chunks cleanly.
- **`.gitignore` Missing Test Outputs:** `test-results/` and `playwright-report/` are not ignored in `.gitignore`.

### 4.5 Naming & Structural Inconsistencies

- **Mixed File Naming Conventions:** Feature pages use PascalCase (`LoginPage.tsx`, `LiveScanPage.tsx`), while contexts/hooks/services use kebab-case or camelCase (`auth-context.tsx`, `useAuth.ts`, `useProjectsData.ts`, `auth.service.ts`). Standardizing conventions (e.g., PascalCase for `.tsx` components/pages, camelCase or kebab-case consistently for hooks/utilities/contexts) improves predictability.
- **No `design-references` / `docs` separation:** Design docs (`Design 1.md`, `Design 2.md`) and HTML prototypes sit in `ai_frontend_Design_refrences/` at the repo root rather than under `docs/`.

---

## 5. Recommended Architecture

Keep the clean feature-based modular architecture while resolving the cycle, unused artifacts, bundle splitting, and config drift:

```text
.
├── docs/
│   ├── ARCHITECTURE_AUDIT.md
│   └── design-references/          # Moved/renamed from ai_frontend_Design_refrences/ (if retained)
├── public/
│   └── favicon.svg
├── src/
│   ├── app/                        # providers, router (with React.lazy), error-boundary, protected-route, not-found
│   ├── components/
│   │   ├── layout/                 # AppShell, Sidebar, TopBar
│   │   ├── shared/                 # Reusable domain-aligned UI primitives
│   │   └── ui/                     # Active shadcn/ui primitives only
│   ├── features/                   # Self-contained domain slices (auth, dashboard, projects, assessments, findings, reports, retesting, ai-settings, audit-logs)
│   ├── hooks/                      # Shared hooks (useDebounce, useWebSocket)
│   ├── lib/                        # api-client, auth-session (breaks cycle), query-client, query-keys, zod-schemas, formatters, utils
│   ├── mocks/                      # DEMO-only dataset + README
│   ├── services/                   # Typed API services (import apiClient + auth-session, no circular refs)
│   ├── styles/                     # tokens.css, index.css
│   └── types/                      # domain.ts
└── tests/e2e/                      # Playwright smoke tests
```

---

## 6. Migration Plan

1. **Break Circular Dependency:** Extract in-memory token/user state from `src/services/auth.service.ts` into `src/lib/auth-session.ts` so `api-client.ts` and `auth.service.ts` both depend on `auth-session.ts` with zero cycle.
2. **Repair Configs & Ignores:**
   - Replace `__dirname` with `import.meta.dirname` in `vite.config.ts` and `vitest.config.ts`.
   - Update `eslint.config.js` and `.prettierignore` to ignore the actual reference folder (`docs/design-references` or `ai_frontend_Design_refrences`) and `test-results/`.
   - Add `test-results/` and `playwright-report/` to `.gitignore`.
3. **Clean Unused Assets, Files & Dependencies:**
   - Remove leftover template assets (`src/assets/hero.png`, `src/assets/react.svg`, `src/assets/vite.svg`, `public/icons.svg`) and redundant `.gitkeep` files in populated directories.
   - Remove unused shadcn primitives (`chart.tsx`, `progress.tsx`, `scroll-area.tsx`, `separator.tsx`) or adopt them where appropriate.
   - Hard-code `theme="dark"` in `src/components/ui/sonner.tsx` (removing `next-themes` dependency) and remove unused `@fontsource-variable/geist` (plus reconcile `cn` vs `clsx`/`tailwind-merge`).
4. **Code-Split Routes:** Convert page imports in `src/app/router.tsx` to `React.lazy()` wrapped in `<Suspense fallback={<LoadingSkeleton variant="card" />}>` to eliminate the `> 500 kB` chunk warning.
5. **Re-Verify All Quality Gates:** Run `npx tsc --noEmit`, `npm run build`, `npx eslint . --max-warnings=0`, `npx prettier --check .`, `npm test`, and `npm run test:e2e`.
