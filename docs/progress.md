## Phase O6 — WebSocket progress — COMPLETE

Date: 2026-12-17  
Tag: phase-O6-complete

### Verified

- Backend WS delivery: `backend/tests/test_ws_delivery.py` — 2 passed in 2.58s
  - Authenticated TestClient receives the `scan.stage` envelope in < 2s
  - Unauthenticated WebSocket connection rejected
  - No HTTP polling in the test path
- Browser WS delivery: `frontend/tests/e2e/ws-delivery.spec.ts` — 1 passed
  - Job-detail HTTP delayed 30s, scan-event HTTP blocked
  - `scan.log` rendered within 5s of navigation
  - `window.__wsState === 1`, `ws-event-count > 0`
- Full backend: 131 passed, 2 skipped
- mypy strict: 97 source files clean
- Frontend unit: 19 passed
- Python: 3.14.10. The roadmap specified 3.11+. Watch for library wheel gaps in later S* and R* phases.

### Fixes made in this phase

- Redis pub/sub cleanup now closes the subscription even if unsubscribe raises
- Invalid-event logs redact the rejected payload
- Pydantic mypy plugin enabled
- Retry-delay type fix preserved timing
- Docker mock network-ownership labels fixed
- Production ownership check retained

### Notes

- Two skips in the full backend suite: see pytest output
- PostgreSQL port 55432 refused connections from the test runner. Verification used a disposable loopback cluster, cleaned up afterward.
- Leftover backup files (`.bak`, `.backup`, `.save`) removed before commit

### Next

- Phase O7 — Orchestration gate

## Phase 01 — Make verification reproducible — UNVERIFIED

2026-12-21, base revision `9332c72`, local changes pending verification.

- Read the pre-import guard before preparing the runner. Extracted it to
  `backend/tests/config_guard.py` and retained the default test file path.
  Test-mode settings ignore the development dotenv file. Existing files preserved.
- Audited backend fixture destinations. Database fixtures use the guarded URL.
  Cleanup fixtures expect `b7d2e91a4c83`. WebSocket and event tests use Redis DB 0.
  Corrected the Celery integration readiness probe to use the broker.
  Celery now honors the separate broker and result settings.
- Added `backend/tests/unit/test_test_config.py` for missing files, preservation,
  development destination, ports, Redis DB selection, environment, token format
  and effective Celery settings with and without automatic environment overrides.
- Added a generated private configuration and disposable PostgreSQL/Redis
  runner in `backend/scripts/verify_test.py` and `backend/tests/compose.test.yaml`.
  CI uses this baseline. Privileged O7 integration requires explicit dispatch.
- Initial baseline for this revision is UNVERIFIED. No tests, services,
  migration, connection checks or teardown executed by the implementer.
  Current pass, failure and skip counts are unknown. The O6 numbers above
  are historical only. No observed runtime failures to assign.
- Route setup, guard, migration, database identity, transport and Celery
  configuration failures to 01. Route delivery regressions to O6, lifecycle
  and orchestration regressions to O7, honesty regressions to O8 and other
  unit failures to their owning module. Stop on a failed prerequisite.

## Phase F1 — React baseline — UNVERIFIED

2026-12-21, base revision `9332c72`. Inspected the frontend entry point,
provider tree, shared router, services, npm lockfile v3 and test discovery.
Prepared an isolated copy of the tracked working files without local environment
files, installed modules, build outputs or browser results. No frontend source,
styles, assertions or dependencies changed.

- The shared router protects the application shell. Audit logs and AI settings
  have the additional head guard. Demo mode restores browser storage. API mode
  requests the current session. Findings, retest, report and AI services lack
  matching registered backend routes in this checkout.
- Historical December 17 browser artifacts list six failed tests with timeout
  contexts, including login navigation. They have no clean-install provenance.
  O6 recorded 19 frontend unit passes. Neither establishes the F1 result.
- Manual execution pending for npm ci, typecheck, ESLint, Vitest, Vite build,
  demo login/role checks and mocked API session checks. Current diagnostic
  counts, skips and bundle output unknown. No boot or build defect confirmed.

## Phase 01 — Verification follow-up — PASS

2026-12-21, working tree based on `9332c72`. This run supersedes the pending
verification status above. The existing test environment and application
volumes were left in place.

- `backend/` with uv and the frozen lock. Initial Ruff SIM300 in the new
  Redis selection test corrected by reversing the equality operands.
  `uv run --frozen ruff check app tests scripts/verify_test.py` passed.
  `uv run --frozen mypy app tests` passed across 99 source files.
- `uv run --frozen python -m scripts.verify_test --preflight` passed 13 cases
  before infrastructure startup, including missing file, development database,
  wrong ports, invalid service tokens and effective Celery selection.
- `uv run --frozen python -m scripts.verify_test` exited 0. Bounded Compose
  startup, Alembic upgrade to head b7d2e91a4c83, test database identity and
  authenticated Redis DBs 0, 1 and 2 passed. Real Celery health task passed.
  Unit, honesty and WebSocket baseline passed 137 tests, including the same
  13 preflight cases. Combined 138 distinct passes, 0 failed, 0 skipped.
- Project teardown passed. Docker label queries confirmed 0 containers,
  0 networks and 0 volumes for this run. No privileged O7 tests executed.

## Phase F1 — Verification follow-up — PASS

2026-12-21, same checkout. `bash scripts/f1/verify.sh` exited 0. The repository
harness copies tracked working files into a fresh directory, excluding local
environment files and prior outputs. Node 24.22.2, npm 12.2.0, npm ci installed
593 packages from the lock. No frontend source, style or dependency changes.

- Typecheck and build each reported 0 TypeScript errors. ESLint reported
  0 errors and 0 warnings. Vitest passed 19 tests in 9 files, 0 skips.
- Vite transformed 3,297 modules in 1.20 seconds and produced 40 files
  totaling 1,459,779 bytes. One size warning for the 684.25 kB entry chunk
  (218.33 kB gzip). No build failure.
- Three demo Playwright tests passed covering login, protected refresh,
  logout, developer denial at AI settings and project wizard navigation.
  One API-mode production preview test passed using local intercepted responses
  for anonymous redirect, login and developer denial at audit logs.
  Four browser passes, 0 failures, 0 skips. No live API or AI service used.
  Demo orchestration, real integration and standalone browser WS are outside F1.

## Phase F2 — Assessment settings across reloads — PASS

2026-12-21, working tree based on `9332c72`. The four existing project tests
passed before changes. A new Playwright case reproduced the missing settings
editor on the previous build. The first expanded rerun was interrupted, so the
results below are from a fresh, complete run.

- Registration now retains its draft identity through Back, Edit and reload.
  After Step 1, the wizard and project editor use the same user-, mode- and
  project-specific session draft. Returning to Step 1 updates the project.
- ProjectDetailPage displays saved values and reuses Step3Config for head edits.
  DraftProvider.saveConfig uses projectsService.saveScanConfig, cancels pending
  reads for that project and updates the assessmentConfig query only after
  success. Review retries a failed settings write without another approval.
- `bash scripts/f1/verify.sh` exited 0. Locked install 593 packages, typecheck
  and build 0 TypeScript errors, ESLint 0 errors and 0 warnings, Vitest 19/19
  across 9 files. Vite transformed 3,297 modules in 1.01 s. Existing chunk
  size warning remains. Playwright demo 3/3, mocked API 3/3. No skips.
  Standalone strict TypeScript and ESLint checks on the new spec also passed.
- `scripts/f1/assessment-settings.spec.ts` checked six fields on two projects,
  delayed reads, separate users, developer read-only access, Back, reload,
  reopening an unfinished project, failed PUT and retry, one registration
  and approval, and new browser contexts reloading saved API fixture data.
  No jobs submitted. Local intercepted responses only. Live persistence
  was outside this frontend check. No backend or migration changes.

## Phase F3 — Restore the session safely — PASS

2026-12-21, working tree based on `9332c72`. Four existing auth/project
service tests passed. Against the prior preview, one of the first eight new
browser cases passed and seven failed. The protected route already retained
its pending state. A ninth regression covers a refresh service outage.

- `authService.getMe` shares the in-flight identity request. `AuthProvider`
  initializes on mount or explicit retry, shows a retry panel for connection
  failure and clears React Query on logout or session expiration. Login waits
  for initialization. No credentials were added to web storage.
- `api-client.ts` excludes auth endpoints from automatic refresh, shares a
  refresh result among requests issued together, guards against late responses
  from previous sessions and permits at most one replay. Refresh or replay
  401 ends the session. Forbidden resources and outages retain the session.
  Logout waits for any pending rotation and reuses the CSRF cookie/header.
  `query-client.ts` suppresses automatic retries for 401, 403 and failed refresh.
- `bash scripts/f1/verify.sh` exited 0 with 593 locked packages. Typecheck,
  build and lint passed with 0 TS errors and 0 ESLint errors or warnings.
  Vitest 19/19 in 9 files. Vite transformed 3,297 modules in 1.55 s with
  the existing chunk-size warning. Playwright 3 demo and 12 mocked API
  passes, including 9 session cases. 34 distinct tests, 0 failures, 0 skips.
  The new spec also passed standalone strict TypeScript and ESLint checks.
- `scripts/f1/session.spec.ts` verified one identity check per load, anonymous
  startup with zero refreshes, offline recovery, three 401s including a late
  response sharing one refresh, rotated CSRF, refresh/replay 401 termination,
  replay 403, logout followed by Back and a new account fetching fresh data,
  and refresh 503 followed by explicit retry. Two startup cases repeated in
  development StrictMode passed. Only local intercepted API requests were used.
  Live server revocation during an outage cannot be confirmed by the browser.

## Phase F4 — Separate demo data from live screens — PASS

2026-12-21 · Base 9332c72 with existing local changes preserved.

- All six new live-mode cases in scripts/f1/live-data.spec.ts failed on
  the previous build. They now pass for empty accounts, missing features,
  invalid IDs and unknown routes, authorized report selection, missing
  findings on dashboard and scan detail, and a simulated network timeout.
- frontend/src/hooks/useProjectQueries.ts and the dashboard, projects,
  findings and assessment views distinguish missing data from zero results.
  ReportsPage and RetestPage use authorized projects. AiSettingsPage and
  scan detail no longer supply invented live state. Demo smoke checks cover
  visible labels. Remember device is supported by login and refresh in
  backend/app/api/v1/routers/auth.py through _set_auth_cookies.
- bash scripts/f1/verify.sh in a disposable locked copy passed typecheck
  and lint with zero diagnostics, Vitest 19/19, production build (3,297
  modules, existing chunk-size warning), Playwright demo 3/3 and mocked
  API 18/18. Separate Playwright ws-delivery passed 1/1 with a local
  fixture. Total 41 passed, 0 failed, 0 skipped in these runs. Standalone
  strict TypeScript and ESLint passed for the new browser spec.
- Local fixtures only. No live feature endpoints, AI calls, scanning or
  privileged orchestration tests. The older orchestration empty-findings
  expectation requires a successful findings response to be applicable.

## Phase F5 — Verify service contracts — PASS

2026-12-21 · Base 9332c72 with prior working changes preserved.

- Compared frontend/src/services against backend/app/api/router.py,
  backend/app/api/v1/routers and backend/app/schemas for auth, projects,
  scopes, saved configuration, scan history and audit logs. Default HTTP
  base is /api/v1. Projects follow page/page_size and audit follows
  next_cursor. Scan history rejects cursor loops. Project and audit actors
  retain returned identity information without assuming head privileges.
  Paused projects are supported. Unknown audit roles display as unknown.
- Added frontend/src/services/contracts.test.tsx. Baseline typecheck and
  19 tests passed. Initially 10 of 15 added cases failed. A second group
  exposed structured scope errors and repeated cursors. All 18 now pass.
  Coverage includes cookie auth, CSRF on writes, snake_case mapping,
  camelCase configuration without server metadata, malformed successes,
  401/403/404, both 422 detail forms and escaped ErrorPanel text.
  MSW 3.0.10 lib/_chunks/shared-options.d.ts supports onUnhandledFrame.
  Error mode retained. No network fallback or type suppressions added.
- frontend npm run typecheck, npm test and npm run lint passed. The
  disposable bash scripts/f1/verify.sh now includes untracked source tests.
  Locked run had 0 TS diagnostics, 0 lint errors or warnings, 37/37 Vitest
  in 10 files, 3/3 demo, Vite 3,297 modules in 987 ms with existing chunk
  warning. Initial mocked browser run 17 passed and 1 failed because the
  missing-config fixture omitted the backend detail. Updated only its 404
  response in scripts/f1/assessment-settings.spec.ts to match ProjectService
  get_scan_config. Standalone strict tsc and ESLint passed for that spec.
  Reran npm run test:e2e -- --config=api.config.ts --workers=1 --reporter=list
  in the same disposable copy. All 18 passed. Final 58 distinct tests passed,
  0 failed, 0 skipped. git diff --check -- frontend/src passed.
- Local fixtures only. Unregistered findings, reporting, AI and retest
  endpoints have no live contract to verify. No live backend or scanning.
  The missing-config distinction depends on the current 404 detail string.

## Phase F6 — Accept the frontend — PASS (demo only)

2026-12-21 · main 9332c72bf93509540bf7ca5534b60116f7034e75 plus local
changes. Ran bash scripts/f1/verify.sh --f6 from the repository root.
Disposable copy, npm ci, Node 24.22.2, npm 12.2.0, 593 locked packages.
The F6 option runs the full demo project without the F1 file filters.
No integration project or live backend. Live behavior UNVERIFIED until B6.

- Baseline typecheck, lint, production build, 37 Vitest and 4 demo cases
  passed. Extra Chromium review at 375 x 812 reproduced 55 px horizontal
  overflow at both document and main on the dashboard. Activity grid
  extended to x=430. frontend/src/features/dashboard/DashboardPage.tsx
  DashboardPage now uses grid-cols-1 below lg in loading and loaded grids.
- Intercepted development-server navigations timed out on different steps
  in two attempts. Repeated against a separately bundled, loopback-only
  demo with external and API requests blocked. Only dashboard width failed
  before the fix. scripts/f6/review.spec.ts and preview.config.ts verified
  keyboard focus, Tab and Enter, login and project form errors, correction
  and login, four direct steps, disabled incomplete approval and unknown
  step redirect. All measured widths now have 0 px overflow. The final
  clean run was repeated after a temporary terminal session disappeared.
- Post-fix npm run typecheck, npm run lint and npm run build passed with
  0 TS diagnostics and 0 ESLint errors or warnings. Standalone strict tsc
  and ESLint passed for the additional preview config and review.
- npm test passed 37/37 across 10 files. formatters 3, zod-schemas 4,
  auth.service 2, contracts 18, demo-mode 1, findings.service 1,
  projects.service 2, scans.service 2, scan-honesty 2, assessment-config 2.
- Playwright 1.65.2, headless Chromium 156.0.8078.47. --project=demo
  --list discovered 4 in 3 files. auth 2, orchestration 1, smoke 1 all
  passed. Separate demo preview review 1/1. Total 42 passed, 0 failed,
  0 skipped. Recharts emitted initial dimension warnings in development.
- Vite production build 3,297 modules in 7.12 s. dist 40 files, 1,468,865
  bytes (438,131 bytes gzip summed per file at level 9). 37 JS 1,371,664
  bytes, CSS 87,185, HTML 494, SVG 9,522. Largest JS 687,166 bytes,
  existing 500 kB chunk warning. No outstanding failing frontend gate.

## Phase B1 — FastAPI and deployment settings — PASS

2026-12-21 · Base 9332c72 with prior local changes preserved.

- Baseline import succeeded with generated settings. GET /ready returned
  404. backend/app/main.py now separates health_check from readiness_check.
  PostgreSQL SELECT 1 and Redis PING share a two-second asyncio deadline.
  Responses contain only ready or degraded status and disable caching.
  Startup reconciliation warnings omit driver tracebacks. API import
  rejects blank signing keys. Settings requires a database URL and retains
  the 64 lowercase hex service secret constraint. Test setup supplies a
  throwaway signing key when absent.
- compose.infrastructure.yaml owns PostgreSQL, Redis, volumes and the
  shared network. User and database names must be supplied explicitly.
  compose.backend.yaml shares API and worker overrides and keeps privileged
  services behind a profile. docs/dev-setup.md records precedence and the
  supported development command. A generated Compose render checked the
  127.0.0.1:8000 publication, loopback ports and default service selection.
  No development services or privileged integration jobs were started.
- Python 3.14.10, uv 0.13.13. uv lock --offline --check resolved 87 packages.
  uv sync --offline --locked --check checked 83 installed packages with no
  changes. The read-only default cache was replaced for these commands by
  a temporary cache. Ruff and mypy passed on six affected Python files.
  git diff --check passed. No dependency, image definition or migration edits
  in backend/pyproject.toml, backend/uv.lock, backend/Dockerfile or migrations.
- A sandbox preflight timed out with synchronous liveness. Async liveness
  passed the repeated preflight. Final backend command
  uv run --frozen --no-sync python -m scripts.verify_test --b1 passed 13
  guard cases, 6 import/readiness cases and 2 integration executions of
  test_api_readiness. 21 passes, 0 failures, 0 skips. Migrations, database
  identity and authenticated Redis 0/1/2 passed on disposable tmpfs. With
  Redis running, health and readiness returned 200. With only that Redis
  stopped, health returned 200 and readiness returned 503 degraded. Exact
  response checks passed, including mocked database, Redis and timeout
  failures. Project-scoped teardown passed. FastAPI used TestClient, with
  no deployment or live browser acceptance.

## Phase B2 — Verify migrations without data loss — PASS

2026-12-21 · Base 9332c72 plus existing uncommitted work.

- backend/alembic.ini resolves script_location to backend/migrations.
  migrations/env.py uses get_settings and Base.metadata. Alembic history
  and heads confirmed one chain from c6d8b762ff46 through 8fa9f45e2779,
  6523b70dd6fd, da52fc1eac33, 46c86d035b3f, ea990decab85, 93e710b912f0
  to the sole reviewed head b7d2e91a4c83. No schema correction needed.
- From backend/ ran uv run --frozen --no-sync python -m scripts.verify_test --b2.
  13 configuration tests plus 4 migration cases passed, 0 failed, 0 skipped.
  Ruff and mypy passed for scripts/verify_test.py and tests/migration_cases.py.
- One new tmpfs PostgreSQL cluster, three independent empty schemas. The
  container bootstrap identity created a NOLOGIN, NOSUPERUSER, NOCREATEDB,
  NOCREATEROLE owner. Alembic used that effective role via PGOPTIONS.
  No admin grants or stamps. Fresh head matched 18 model tables plus
  alembic_version and Alembic command.check found no pending operations.
- Upgrade and rollback fixtures each seeded a linked user, project, completed
  job and event at ea990decab85. 93e710b912f0 backfilled simulation with
  NULL result_summary. A nested JSONB summary and all prior row data survived
  upgrade and repeat upgrade. Verified cleanup primary key, independent
  lifetime, defaults, status and attempts checks, duplicate rejection and
  ordered status/next_attempt_at index. A pending task survived repeat upgrade.
- Only the separate empty-queue fixture went back one revision and forward
  again. Populated cleanup tasks would be lost on downgrade. Do not downgrade
  across 93e710b912f0 with needed execution modes or summaries. Project-only
  teardown passed. Existing databases, migrations and models were untouched.

## Phase B3 — Authentication and roles — PASS

2026-12-21 · Base 9332c72 plus existing working changes.

- Reviewed backend/app/api/v1/routers/auth.py login, refresh_session and
  logout, app/api/dependencies.py get_current_session_and_user and
  require_role, app/core/security.py, rate_limit.py, csrf.py and
  app/models/session.py UserSession. Kept both role definitions and the
  existing cookie contract. Initial auth and hardening baseline 11/11.
- Five new backend cases initially failed. app/main.py validation_error
  now omits rejected login inputs from 422 responses. _verify_session_csrf
  denies writes for sessions lacking a binding. scripts/seed_dev.py requires
  explicit development in both process and settings. The database boundary
  was mocked for seed checks. No seed ran. The script is excluded via
  backend/.dockerignore and Dockerfile COPY scope. Updated docs/dev-setup.md.
- From backend/ ran uv run --frozen --no-sync python -m scripts.verify_test
  --b3. Final 13 guard and 23 auth/security tests passed, 0 skipped. Isolated
  PostgreSQL and Redis, migration and project-only teardown passed. Ruff
  and mypy --explicit-package-bases passed on the five affected Python files.
- tests/unit/test_auth.py covers generated login, rotation, old and revoked
  session 401s, logout, missing/mismatched/unbound CSRF 403, inactive user
  401, same-session admin 200 to 403 after demotion, cookie flags and
  five rejected attempts then 429. Checked response bodies, non-cookie
  headers, captured logs and audit details for generated sensitive values.
  Session and CSRF delivery uses Set-Cookie as designed.
- scripts/f1/session.spec.ts reproduced stale head navigation after refresh.
  The first fix updated role but left the projects query loading after cache
  clearing. api-client.ts and AuthProvider now use the validated refreshed
  identity. AppShell remounts protected content on identity/role change.
  Sidebar restricts audit navigation to head. Final mocked Playwright
  session suite 10/10, Vitest 37/37, no skips. Frontend typecheck, lint,
  production build, strict spec typecheck and lint passed. Seed identifiers
  and credential absent from 37 built JS chunks and 78 backend Python
  release input files. git diff --check passed. No release image built.
  Live browser/backend acceptance remains for B6.

## Phase B4 — Project ownership and approvals — PASS

2026-12-21 · Base 9332c72 with pre-existing local edits preserved.
Permissions for an existing project follow the authenticated global role
and that project's owner and membership records.

| Operation | Developer owner | Developer member | Unrelated developer | Head |
|---|---|---|---|---|
| Read project, scope and settings | Yes | Yes | No | Yes |
| Edit name, environment or description | Yes | Yes | No | Yes |
| Validate without private allowance | Yes | Yes | No | Yes |
| Edit URL or draft scope, set status or archive | Yes | No | No | Yes |
| Assign, transfer or clear ownership | No | No | No | Yes |
| Allow private ranges, approve scope or write settings | No | No | No | Yes |

Developers may create self-owned projects. Assignment to another account
requires head authority. ProjectService checks the write policy before
applying mixed patches. PATCH and DELETE share the owner restriction for
archiving. Approval fields are server-controlled. Ownership, status, URL
and scope changes clear approval through ProjectRepository.invalidate_approval.

- Inspected backend/app/api/v1/routers/projects.py, security/project_access.py,
  services/projects.py, services/scope_validation.py, schemas/projects.py and
  repositories/projects.py. Scope validation uses the saved data. Approval
  rechecks the project URL, scope identity, revision and head authority
  after validation under ordered locks. Conflicts return 409. The browser
  sends expected_revision from the saved draft. Older clients may omit it
  and validate the current saved scope with the same in-flight race check.
- Existing five project/access tests passed before edits. Five new backend
  cases and the frontend revision contract initially failed. Final backend
  command from backend/ was uv run --frozen --no-sync python -m
  scripts.verify_test --b4. 13 guards and 12 project/access cases passed.
  test_projects.py covers denied writes, forged fields, transfer, URL
  invalidation and two overlapping edit/approval requests. The approved
  fingerprint and revision matched the persisted response. Controlled
  resolver, generated records, disposable PostgreSQL and Redis only.
  Migration and project teardown passed. No job launched.
- Ruff and mypy passed for seven backend files. Frontend typecheck, lint,
  production build, Vitest 38/38 and two mocked assessment-settings
  Playwright cases passed. Standalone wizard spec typecheck and ESLint
  passed. 65 total tests passed, 0 failed, 0 skipped. git diff --check
  passed. Live browser/backend acceptance remains for B6.

### 2026-12-21 — B5 configuration persistence and audit — PASS

Working tree based on 9332c72. The original 11 project/audit tests passed.
With four new regressions, 3 failed and 12 passed before implementation.
Rollback already worked. Validation, concurrent writes and detail redaction
required fixes.

- ScanConfigUpdate validates wizard identifiers, unique selections and strict
  limits (1–20 workers, 300–28800 seconds, 1–200 requests/s). Existing
  profiles remain readable. No migration.
- PUT scan-config uses expected_updated_at from the original GET/PUT for
  edits. Omission means create only. Project locking and timestamp comparison
  produced one 200 and one 409 for competing saves. A forced failure after
  flush preserved the earlier profile and audit count. AuditService.record
  filters details before hashing and writing. Listing filters legacy details
  without rewriting history. Verified tied timestamp order by descending UUID,
  project isolation, head access and developer denials.
- From backend, uv run --frozen --no-sync python -m scripts.verify_test --b5
  passed 13 guards and 15 project/audit tests. Disposable migration,
  connection checks and teardown passed. Ruff and mypy passed on eight files.
- Frontend npm run typecheck, npm run lint, npm test (38 in 10 files) and
  npm run build passed. Disposable production copy, mock-api Playwright
  assessment-settings.spec.ts, 3 passed including 422 versus 409, stale
  draft reload and explicit recovery. Standalone spec tsc and ESLint passed.
  Final total 69 passed, 0 failed, 0 skipped. git diff --check passed.
- Generated data and local mocks only. No jobs submitted. Browser integration
  with a live backend remains unverified until B6.

### 2026-12-21 — B6 full local application — PASS

Working tree based on 9332c72. From backend, run
`uv run --frozen --no-sync python -m scripts.verify_test --b6` with installed
frontend dependencies and Playwright Chromium. The runner uses a temporary
production build with demo mode disabled, loopback FastAPI, generated users,
mock resolution for project.invalid and disposable PostgreSQL and Redis.

- Initial build copy omitted tests/mocks required by TypeScript. Corrected
  the fixture. First live run reproduced 404 on scope validation after 201
  project creation. Step2Scope now saves on Continue before validation.
  Step4Review passes that revision to approveScope without a second write.
- scripts/b6/application.spec.ts passed twice against real HTTP endpoints.
  One scope PUT, validation, approval and settings PUT each returned 200.
  Project UUID matched browser path, project, settings and audit targets.
  Both before and after restarting only the API process with sessions open,
  the head saw identical settings and the unrelated developer received
  403 for project, settings and audit. Browser denied access. Findings
  returned 404 and showed Findings unavailable without zero-risk text.
  Both sign-outs returned 200, followed by 401 and protected redirects.
- Final counts across distinct checks were 13 guards, 1 live Chromium,
  3 mock-api wizard cases and 38 Vitest tests across 10 files. 55 passed,
  0 failed, 0 skipped. Production build, frontend typecheck and lint,
  standalone spec tsc and ESLint, two runner files Ruff and mypy, migration,
  readiness, project teardown and git diff --check passed. No assessment
  submitted. No worker, real target resolution or persistent volume used.

### 2026-12-21 — O1 queue separation — PASS

Working tree based on 9332c72. Generated Compose rendering initially showed
the backend and worker broker on DB 0 with no explicit result mapping.
Corrected the shared environment, host template and missing-URL defaults.
Redis receives a raw generated password and URL consumers receive its
percent-encoded form once. The test includes reserved delimiters, a plus
sign and a literal percent escape. No local environment file was changed.

From backend, `uv run --frozen --no-sync python -m scripts.verify_test --o1`
passed with disposable PostgreSQL and Redis. Rendered backend and worker
used redis port 6379 with app 0, broker 1 and results 2. Live loopback
clients used 127.0.0.1 port 56379. WebSocket subscriber and publisher both
selected DB 0, Celery read/write selected DB 1 and the result key existed
only in DB 2. Pub/Sub delivery alone does not establish the selected DB.

The initial failed publish exceeded five seconds. A reserved non-listening
loopback socket reproduced 6.03 s with publish retries disabled. Bounding
Kombu connection retries reduced that probe to 0.23 s. With disposable
Redis stopped, both retry modes raised OperationalError within five seconds.
The outage test ignores results to isolate broker publication. Recovery
restarted only that project's Redis and used a fresh worker and client.

Final run had 14 guards, 1 initial health task test, 3 WebSocket checks,
2 failure checks and 1 recovered health task test. 21 executions passed,
0 failed, 0 skipped. Both workers returned worker_ready. No other task was
submitted. Migration, readiness, teardown, Ruff and mypy on eight files
and git diff --check passed. Existing development services were not started.
