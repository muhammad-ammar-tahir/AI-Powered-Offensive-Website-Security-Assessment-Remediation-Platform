# Restructuring Report — AI-Powered Offensive Website Security Assessment Platform

**Date:** 2026-12-09  
**Scope:** Complete architecture audit, design-reference reorganization, circular-dependency resolution, configuration repair, and validation across Phases 1–10.

---

## 1. Previous Folder Structure

Prior to restructuring (at Phase 1 audit):

```text
.
├── ai_frontend_Design_refrences/
│   ├── ai_security_assessment_platform_dashboard/
│   ├── ai_security_assessment_platform_login/
│   ├── ai_security_platform_ai_provider_settings/
│   ├── ai_security_platform_audit_logs/
│   ├── ai_security_platform_dashboard/
│   ├── ai_security_platform_finding_detail/
│   ├── ai_security_platform_findings/
│   ├── ai_security_platform_live_scan_monitoring/
│   ├── ai_security_platform_projects/
│   ├── ai_security_platform_register_assessment_project/
│   ├── ai_security_platform_register_project_assessment_config/
│   ├── ai_security_platform_register_project_authorized_scope/
│   ├── ai_security_platform_reports/
│   ├── ai_security_platform_retest_verification/
│   └── obsidian_sentinel/
├── public/ (favicon.svg, icons.svg)
├── src/
│   ├── app/ (error-boundary.tsx, not-found.tsx, protected-route.tsx, providers.tsx, router.tsx)
│   ├── assets/ (hero.png, react.svg, vite.svg)
│   ├── components/ (layout/, shared/, ui/, plus .gitkeep files)
│   ├── features/ (ai-settings/, assessments/, audit-logs/, auth/, dashboard/, findings/, projects/, reports/, retesting/, plus .gitkeep files)
│   ├── hooks/, lib/, mocks/, services/, styles/, types/ (plus .gitkeep files)
└── tests/e2e/smoke.spec.ts
```

---

## 2. Final Folder Structure

The React + TypeScript + Vite application remains at the repository root:

```text
.
├── design-references/
│   ├── ai-settings/ (sample 1.html, sample 2.html)
│   ├── audit-logs/ (sample 1.html, sample 2.html)
│   ├── dashboard/ (sample 1.html, sample 2.html, sample-alt.html)
│   ├── finding-detail/ (sample 1.html, sample 2.html)
│   ├── findings/ (sample 1.html, sample 2.html)
│   ├── live-scan/ (sample 1.html, sample 2.html)
│   ├── login/ (sample 1.html, sample 2.html)
│   ├── other-designs/
│   │   ├── obsidian-sentinel/ (Design 1.md, Design 2.md)
│   │   └── retest-verification/ (sample 1.html, sample 2.html)
│   ├── project-registration/
│   │   ├── config/ (sample 1.html, sample 2.html)
│   │   ├── details/ (sample 1.html, sample 2.html)
│   │   └── scope/ (sample 1.html, sample 2.html)
│   ├── projects/ (sample 1.html, sample 2.html)
│   └── reports/ (sample 1.html, sample 2.html)
├── docs/
│   ├── ARCHITECTURE_AUDIT.md
│   └── RESTRUCTURING_REPORT.md
├── public/ (favicon.svg)
├── src/
│   ├── app/ (error-boundary.tsx, not-found.tsx, protected-route.tsx, providers.tsx, router.tsx)
│   ├── components/ (layout/, shared/, ui/)
│   ├── features/ (ai-settings/, assessments/, audit-logs/, auth/, dashboard/, findings/, projects/, reports/, retesting/)
│   ├── hooks/ (useDebounce.ts, useWebSocket.ts)
│   ├── lib/ (api-client.ts, auth-session.ts, formatters.ts, formatters.test.ts, query-client.ts, query-keys.ts, utils.ts, zod-schemas.ts, zod-schemas.test.ts)
│   ├── mocks/ (README.md, demo-data.ts)
│   ├── services/ (ai.service.ts, audit.service.ts, auth.service.ts, findings.service.ts, projects.service.ts, reports.service.ts, scans.service.ts)
│   ├── styles/ (index.css, tokens.css)
│   ├── types/ (domain.ts)
│   ├── App.tsx
│   ├── main.tsx
│   └── vite-env.d.ts
├── tests/e2e/smoke.spec.ts
├── .env.example, .gitignore, .prettierignore, .prettierrc
├── components.json, eslint.config.js, index.html, package.json, package-lock.json
├── playwright.config.ts, tsconfig.app.json, tsconfig.json, tsconfig.node.json, vite.config.ts, vitest.config.ts
└── README.md
```

---

## 3. Files Moved

All 29 static design-reference files (27 HTML + 2 Markdown) were moved from `ai_frontend_Design_refrences/` into `design-references/`:

- `ai_security_assessment_platform_dashboard/*` → `design-references/dashboard/`
- `ai_security_assessment_platform_login/*` → `design-references/login/`
- `ai_security_platform_findings/*` → `design-references/findings/`
- `ai_security_platform_finding_detail/*` → `design-references/finding-detail/`
- `ai_security_platform_projects/*` → `design-references/projects/`
- `ai_security_platform_live_scan_monitoring/*` → `design-references/live-scan/`
- `ai_security_platform_reports/*` → `design-references/reports/`
- `ai_security_platform_audit_logs/*` → `design-references/audit-logs/`
- `ai_security_platform_ai_provider_settings/*` → `design-references/ai-settings/`
- `ai_security_platform_register_assessment_project/*` → `design-references/project-registration/details/`
- `ai_security_platform_register_project_authorized_scope/*` → `design-references/project-registration/scope/`
- `ai_security_platform_register_project_assessment_config/*` → `design-references/project-registration/config/`
- `ai_security_platform_retest_verification/*` → `design-references/other-designs/retest-verification/`
- `obsidian_sentinel/*` → `design-references/other-designs/obsidian-sentinel/`

---

## 4. Files Renamed

- `ai_frontend_Design_refrences/ai_security_platform_dashboard/sample.html` → `design-references/dashboard/sample-alt.html` (to avoid colliding with `sample 1.html` / `sample 2.html` in `design-references/dashboard/`).

---

## 5. Files Created

- `docs/ARCHITECTURE_AUDIT.md` — Phase 1 read-only architecture audit and migration plan.
- `docs/RESTRUCTURING_REPORT.md` — Phase 10 final restructuring report.
- `src/lib/auth-session.ts` — In-memory session/token store extracted to break the `auth.service.ts` ↔ `api-client.ts` circular dependency.
- `src/vite-env.d.ts` — Vite client and `ImportMetaEnv` TypeScript declarations (`VITE_API_BASE_URL`, `VITE_WS_URL`, `VITE_DEMO_MODE`).

---

## 6. Files Removed (with Reasons)

- `src/assets/hero.png`, `src/assets/react.svg`, `src/assets/vite.svg`, `public/icons.svg` — Unused `create-vite` template assets with zero references in `src/` or `index.html`.
- 14 `.gitkeep` files inside populated `src/` directories (`src/components/{layout,shared}/.gitkeep`, `src/features/*/.gitkeep`, `src/hooks/.gitkeep`, `src/mocks/.gitkeep`, `src/types/.gitkeep`) — No longer needed once directories contained source files.
- `ai_frontend_Design_refrences/` (empty directory removed after moving all 29 files to `design-references/`).

---

## 7. Import Paths Updated

- `src/lib/api-client.ts` — Replaced `@/services/auth.service` import with `@/lib/auth-session` (breaking the circular dependency).
- `src/services/auth.service.ts` — Delegates token/session state to `@/lib/auth-session`.
- `src/app/router.tsx` — Converted eager page imports to `React.lazy()` dynamic imports wrapped in `<Suspense fallback={<RouteFallback />}>`.
- `src/components/ui/sonner.tsx` — Removed `next-themes` `useTheme()` import in favor of explicit `theme="dark"`.
- Full static import scan confirmed `Broken local/alias imports: 0`.

---

## 8. Vite Alias Configuration

- `vite.config.ts` and `vitest.config.ts`: `resolve.alias['@']` uses `path.resolve(import.meta.dirname, './src')` (replacing `__dirname` to eliminate Vite 8's native config loader warning).

---

## 9. TypeScript Configuration Changes

- `tsconfig.json`: Synchronized `"paths": { "@/*": ["./src/*"] }` (omitting deprecated `baseUrl` for TypeScript `~6.0.3`).
- `tsconfig.app.json`: Enabled `"strict": true`, kept `"moduleResolution": "bundler"`, `"jsx": "react-jsx"`, `"paths": { "@/*": ["./src/*"] }`, and added explicit `"exclude": ["node_modules", "dist", "design-references"]`.
- `src/vite-env.d.ts`: Added strict `ImportMetaEnv` typing.

---

## 10. Test Configuration Changes

- `vitest.config.ts`: Scoped unit test discovery to `include: ['src/**/*.test.{ts,tsx}']` with `import.meta.dirname` alias resolution.
- `tests/e2e/smoke.spec.ts`: Added client-side route navigation verification (`/findings`) and `ProtectedRoute` unauthenticated redirect verification (`/dashboard` → `/login`).
- `.gitignore` & `.prettierignore`: Added `test-results/`, `playwright-report/`, `coverage/`, `.env`, `.env.*` (`!.env.example`), `__pycache__/`, `*.py[cod]`, `.venv/`.

---

## 11. Build Results

- `npm run build` (`tsc -b && vite build`): **PASS** — 0 TypeScript errors, 3292 modules transformed, built in `1.18s` with lazy-split feature chunks.

---

## 12. Lint Results

- `npm run lint` (`eslint .`) & `npx eslint . --max-warnings=0`: **PASS** — 0 errors, 0 warnings (`eslint.config.js` updated to ignore `design-references`, `test-results`, `playwright-report`).
- `npx prettier --check .`: **PASS** — all matched files conform to `.prettierrc`.

---

## 13. Test Results

- `npm test` (`vitest run`): **PASS** — 2 test files (`src/lib/formatters.test.ts`, `src/lib/zod-schemas.test.ts`), 7/7 tests passed.
- `npx playwright test`: **PASS** — 2/2 tests passed (`11.3s`) in `tests/e2e/smoke.spec.ts`:
  - `login -> dashboard -> register wizard step 1 -> step 2 scope validation` (`5.8s`)
  - `unauthenticated user is redirected to /login by ProtectedRoute` (`3.4s`)

---

## 14. Remaining Issues

- **Chunk Size Advisory:** Vite reports `index-*.js` (`681.61 kB` / `217.47 kB` gzip) exceeds the 500 kB default warning threshold due to shared vendor dependencies (React, TanStack Query/Table, Radix); `build.rolldownOptions.output.codeSplitting` can be tuned later if desired.
- **Unused Optional Dependencies / UI Primitives:** `framer-motion` (reserved by the fixed stack) and 4 shadcn primitives (`chart.tsx`, `progress.tsx`, `scroll-area.tsx`, `separator.tsx`) are present on disk but not yet imported by screens.
- **Unimplemented Platform Layers:** Backend REST/WebSocket APIs, Docker/Kali scanner workers, and AI provider proxy services are intentionally out of scope and documented in `README.md`.

---

## 15. Instructions to Run Locally

```bash
# 1. Install dependencies
npm install

# 2. Configure environment (use VITE_DEMO_MODE=true for offline demo data)
cp .env.example .env

# 3. Start development server
npm run dev

# 4. Run verification checks
npm run build
npm run lint
npm test
npx playwright test
```
