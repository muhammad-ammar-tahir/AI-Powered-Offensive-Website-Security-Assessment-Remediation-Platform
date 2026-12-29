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

### 2026-12-21 — O2 job state integrity — PASS

Working tree based on 9332c72. The original 24 selected checks passed.
Adding the initial regressions yielded 25 passes and 3 failures covering
savepoint publication, progress/ownership and mode mutation. Both races
already produced one winner through conditional SQL updates.

#### State contract

| Current state | Allowed next states | Invariants |
| --- | --- | --- |
| queued | running, failed, aborted | Only a running claim sets start, first heartbeat and worker identity. Early failure or cancellation leaves start unset. |
| running | completed, failed, aborted | Preserve start and owner. Only the claiming worker writes heartbeats, container identity and worker results. Controller cancellation remains available. Reconciliation rechecks heartbeat age when writing. |
| completed | none | Progress is 100. |
| failed, aborted | none | Progress stays below 100. |

Progress is an integer from 0 through 100 and cannot decrease. Finish time
is assigned once, no earlier than creation, start or the last heartbeat.
Terminal jobs reject further state, heartbeat, container and log writes.
ScanRepository.create_job requires an explicit ScanExecutionMode. The
existing model and migration defaults remain for compatibility. ORM edits
are guarded by ScanJob's before_update listener. The two application SQL
write paths are transition and ScanRepository.record_heartbeat. These
guards do not constrain independent SQL issued outside the application.

The worker uses a per-claim identity. Result summaries are part of the
winning transition. Each transition/log uses one event UUID for storage
and publication. Savepoint release merges pending events into the parent.
Rollback discards only that transaction's events. Publication starts after
outer commit and remains best effort. The database is the durable history.

#### Evidence

From backend, `uv run --frozen --no-sync python -m scripts.verify_test --o2`
passed 14 configuration guards and 32 selected job-state checks with
0 failures and 0 skips. The selection excludes cleanup processor tests.
Independent PostgreSQL sessions raced two simulated claims, then completion
against failure. Each race produced one success and one conflict. Two
distinct published event IDs matched the two stored IDs. Savepoint release
followed by outer rollback emitted nothing, including on session reuse.
Nested rollback preserved the other committed events. Late and wrong-owner
writes, a refreshed heartbeat during reconciliation, simulated worker
failure, cancellation and cleanup registration were covered.

Ruff and mypy passed for eight touched Python files. Migration, connection
checks, project teardown and git diff --check passed. Disposable database
records, local Redis and mocked worker/supervisor calls only. No real jobs,
target access, privileged services or migration changes.

### 2026-12-21 — B3 authentication and roles recheck — PASS

Current working tree based on 4b495bd, with prior O2 edits preserved.
Existing behavior met the checks. No application or test edits for this run.

- From backend, uv run --frozen --no-sync python -m scripts.verify_test --b3
  passed 14 configuration guards and 23 authentication/security checks.
  Generated user login, rotation and logout returned 200. Old and revoked
  sessions failed identity and refresh with 401. Inactive users received
  401. Same-session demotion changed admin access from 200 to 403.
  Missing, mismatched, forged and unbound CSRF failed with 403. Five
  invalid logins returned 401 and the sixth returned 429. Cookie policy
  passed for both environments and remember settings. No generated secrets
  were found in captured logs, audit details, bodies or non-cookie headers.
  The seed guard was tested against a mocked database boundary. Migration,
  readiness and project-only teardown passed. Ruff and mypy passed on ten files.
- Frontend typecheck, lint and 38 Vitest tests in ten files passed. A
  disposable demo-off production build passed, followed by 10 Chromium
  mock-api session tests including role demotion. Total 85 passed, 0 failed,
  0 skipped. No seed email or password markers in 78 backend Python release
  inputs or 40 frontend build files. Dockerfile and .dockerignore exclude
  the seed script. No release image built. git diff --check passed.

### 2026-12-21 — B4 ownership and approvals recheck — PASS

Working tree based on 4b495bd. The earlier B4 permission table still
matches the router, project_access guards, ProjectService and repository
writes. No application or test edits were needed. Prior changes preserved.

- From backend, uv run --frozen --no-sync python -m scripts.verify_test --b4
  passed 14 guards and 16 project/access tests. Local fixture records and
  mocked resolution only. Disposable readiness, migration and teardown passed.
- Cross-project and unauthorized writes returned 403. Forged authorization
  fields and unknown owner IDs returned 422. Project and scope snapshots
  stayed unchanged after denials. A head transfer removed the prior owner's
  archive permission. A private CIDR needed explicit head allowance.
- Both a scope edit and URL edit during approval produced 409. Retrying
  the obsolete revision also produced 409. The new draft remained unapproved.
  Successful approval advanced the saved revision once, stored the fingerprint
  of the saved URL and matched a fresh GET. The fingerprint covers the URL.
  The scope revision tracks scope changes. The wizard submits expected_revision.
- Seven backend files passed Ruff and mypy. Frontend typecheck, lint,
  production build, 38 Vitest tests in 10 files and 3 mock-api Chromium
  assessment settings tests passed. Total 71 passed, 0 failed, 0 skipped.
  git diff --check passed. No live target or assessment execution.

### 2026-12-21 — O2 job state integrity recheck — PASS

Working tree based on 4b495bd including pending O2 changes. The O2 state
contract above still matches ScanStatus, ALLOWED_TRANSITIONS and the two
job write paths, transition and ScanRepository.record_heartbeat. No
application or test edits were needed during this recheck.

From backend, uv run --frozen --no-sync python -m scripts.verify_test --o2
passed 14 configuration guards and 32 selected state/transaction tests.
46 passed, 0 failed, 0 skipped. Cleanup processor tests were outside scope.
Two independent claims and two competing terminal writes each produced
one winner. Both published UUIDs matched the stored events. Late writes
left the terminal snapshot unchanged. Outer rollback published nothing
after savepoint release or session reuse. Nested rollback preserved the
other committed events. Ownership, monotonic time and progress, stale
heartbeat recheck and mode immutability passed. Ruff and mypy passed on
eight files. Readiness, migration, connection checks, disposable teardown
and git diff --check passed. Mocked workers and local fixtures only.

### 2026-12-21 — O3 job permissions and cancellation — PASS

Working tree based on 4b495bd with O2 changes preserved. No migrations.
The original three selected job checks passed with mocked cleanup and queue.
New tests reproduced implicit consent in both active and deep requests,
duplicate submissions, repeated cancellation conflicts, missing policy
checks and raw queue errors in responses.

- Project owners and members can read job history and details. Unrelated
  developers cannot. Launch and cancellation require head authority in the
  router and service. Real mode stays rejected. ScanLaunchRequest inherits
  ScanConfigUpdate limits and requires a strict boolean for acknowledgement.
  Risky requests require both explicit acknowledgement and confirmation.
- ScanLaunchService locks project and scope, verifies approval metadata and
  URL fingerprint, and rejects invalid, blocked or unapproved private CIDRs.
  The saved max_concurrency is treated as a shared project budget for queued
  and running jobs. Equivalent active requests in the same mode conflict
  regardless of module order. Terminal jobs do not block a new request.
- A concurrent duplicate pair returned 201 and 409 with one fake enqueue.
  Revoked approval returned 403, stale fingerprint 409 and invalid options
  422. Denials did not enqueue. Fake queue failure returned 503, persisted
  failed and omitted the generated exception marker from responses and events.
  The existing eight-worker queue-failure fixture explicitly permits eight.
- Cancellation locks and reloads the job. Replaying an abort returns 200
  without another transition, event or cleanup call. Failed jobs remain
  terminal with 409. List, detail and cancellation expose cleanup_status
  from the durable task. A cleanup timeout left the job aborted and cleanup
  pending. Actual privileged cleanup was not exercised.
- RunScanButton supplies consent only through typed confirmation.
  scansService.start rejects missing consent before sending. Intercepted
  Chromium checked developer restrictions, closing and reopening the dialog,
  a single explicitly confirmed mock request, and pending versus completed
  cleanup after reload.
- From backend, uv run --frozen --no-sync python -m scripts.verify_test --o3
  passed 14 guards and 6 job tests. Disposable migration, readiness and
  teardown passed. Ruff and mypy passed on seven files. From frontend,
  npm run typecheck, npm run lint and npm test passed with 40 tests in ten
  files. A disposable production build and four mock-api Playwright cases
  passed, including standalone spec tsc and ESLint. 64 passed, 0 failed,
  0 skipped. git diff --check passed. No live queue submissions, external
  resolution, worker execution or changes to environment files or volumes.

### 2026-12-21 — O4 supervisor isolation and ownership — PASS (mocked)

- Based on 4b495bd with existing local changes preserved. The original 40 mocked
  cases passed after rerunning outside the restricted terminal where in-process
  HTTP stalled. New assertions reproduced four failures before the fix.
- In backend/app/services/worker_supervisor.py, ContainerSpawnRequest accepts
  only a canonical job UUID. Unknown body and query inputs are rejected.
  SupervisorService requires a running non-real job, an awaiting_terminal
  cleanup record and the server-selected allowlisted image. The existing
  non-root, read-only, capability, no-new-privileges and resource controls remain.
- spawn_for_job checks both ownership labels, the bridge driver and interface,
  pins the network ID and requires positive firewall acknowledgement. Rollback
  reloads and checks the newly created network before removal. Lost replies
  leave job-label discovery available. _record_incomplete_spawn stores only
  the failed stage on an active obligation and preserves pending/completed work.
- From backend, .venv/bin/python -m scripts.verify_test --o4 passed 14 guards
  and 57 mocked cases, 0 failed and 0 skipped. This includes foreign resources,
  changed rollback ownership, isolation denial, lost replies and late errors.
  Offline Compose rendering with generated settings confirmed no privileged
  default service and only the opt-in supervisor mounting the Docker socket.
  No GUI service is defined. The job hardening test checks the exact Docker
  arguments including absence of bind mounts. Ruff and mypy with explicit
  package bases passed on five affected Python files. git diff --check passed.

#### O4 real-host verification outstanding

- No privileged services, Docker engine calls, live firewall changes or scans.
  Actual bridge attachment by ID, enforcement, effective limits, runtime socket
  isolation and recovery across daemon restarts remain unverified. The separate
  PostgreSQL-backed egress fixture was updated for the stricter contract but
  was not run in this mock-only phase.

### 2026-12-21 — O5 scope enforcement — PASS (offline decisions)

- Reviewed 4b495bd plus local work. ProjectService.approve_scope checks head
  authorization and the saved revision before writing approval. Launch and
  supervisor now share approved_scope_snapshot in app/services/projects.py.
  It includes the scope ID and approver. SupervisorService._require_current_scope
  reloads project and scope, compares the full snapshot, revision and URL
  fingerprint, and checks both creator and approver are still active heads.
  Older snapshots without that evidence are denied.
- L7EgressProxy has no production caller. IP and port rules cannot demonstrate
  host, scheme, method, redirect or path enforcement, including HTTPS and
  tunnels. There is no durable approval-time address pin or continuous
  revocation check. EgressEnforcer.has_network_coverage therefore returns
  false. The supervisor denies network-capable jobs before target resolution,
  firewall or Docker calls, including simulation jobs that request a network.
  Standalone proxy startup, forwarding and HEAD requests are also guarded.
- Live DNS validation and new approvals requiring it are unavailable without
  an authorized resolver. No implicit host, wildcard expansion, raw IP alias,
  encoded or ambiguous path, or scheme transition is accepted by offline
  preflight. Synthetic resolver comparisons detect address changes within
  evaluation only. Offline allow decisions confer no permission to execute.
- New offline cases initially reproduced 12 failures in 23 checks. The
  restricted terminal stalled on async resolver work. The same offline runner
  completed outside that restriction. From backend, .venv/bin/python -m
  scripts.verify_test --o5 passed 14 configuration guards and 61 offline
  cases (75 passed, 0 failed, 0 skipped). The 44 cases in test_scope_egress.py
  asserted zero outbound attempts with socket, resolver, HTTP and listener
  guards. Only stubbed policy and supervisor cases were selected elsewhere.
  Ruff and mypy --explicit-package-bases passed on 12 Python files.
  git diff --check passed. No HTTP or DNS requests, privileged services or
  live jobs. Database-backed, loopback transport and host enforcement tests
  were intentionally excluded and remain unverified in O5.

### 2026-12-21 — O6 WebSocket delivery reproduction — PASS

- Reviewed 4b495bd plus existing local changes. The original ws-delivery
  project discovered and passed one Chromium test. With restart and replay
  added, the same event rendered twice while job HTTP was pending. The
  loading view reads liveLogs before the history merge. LiveScanView now
  retains the envelope event ID and ignores replays for that job. useWebSocket
  releases handlers on close and effect cleanup. buildWsUrl already handled
  the prefix correctly. The backend ws.py route needed no change.
- From backend, .venv/bin/python -m scripts.verify_test --o6 passed 14 guards
  in 0.64 s and 7 socket tests in 8.31 s. The disposable project passed
  readiness, migrations, connection checks and teardown. Authenticated
  publication to receipt took 44.09 ms directly and 40.73 ms through the
  service. Anonymous and unrelated users received 4401 and 4403. Ping/pong,
  silence timeout, invalid-frame warning redaction and unsubscribe passed.
  After committed session revocation, close 4401 arrived in 77.03 ms with
  heartbeat and revalidation accelerated to 100 ms for this test only.
- From frontend, E2E_LIVE_URL=http://127.0.0.1:4173 node_modules/.bin/playwright
  test --project=ws-delivery --output="$(mktemp -d)" --reporter=list passed
  both production builds in Chromium 156.0.8078.47 (18.0 s suite). The URL
  disables the shared demo server. Each case uses its own local preview,
  mocked current user and backend virtualenv socket-only fixture. With job
  detail delayed 30 s and HTTP events blocked, navigation to first log and
  restart to distinct log measured 2362.8 / 1017.3 ms for an origin base
  and 1176.1 / 1013.5 ms for a base ending in /api/v1/. Each socket path had
  one API prefix. Each replay produced one original and one new row. Both
  sockets released listeners. No third connection occurred in the 1250 ms
  observation after 4401. Chromium and disposable loopback services required
  execution outside the restricted terminal.
- The December 17 record measured two backend tests in 2.58 s and a single
  browser case under a 5 s display threshold. The current backend run includes
  both publisher variants, anonymous denial, revocation/redaction and three
  lifecycle tests. Suite duration includes fixture setup. Browser results
  now include two builds and reconnect checks. Both first renders still met
  the original threshold. Browser identity is mocked. Real cookie decisions
  were verified separately through FastAPI TestClient with PostgreSQL and
  Redis. Production revocation latency was not measured.
- Frontend typecheck, standalone spec TypeScript, lint and Vitest (40 tests
  in 10 files, 4.52 s) passed. Ruff and mypy passed on four Python files.
  Final total 63 passed, 0 failed, 0 skipped. git diff --check passed.

### 2026-12-22 — O7 offline integration gate — PASS

Based on 4b495bd plus local changes. A disposable source copy was populated
from tracked and non-ignored working files, including new tests, without Git
metadata, local environment files, installed dependencies or previous builds.
Locked installs used uv sync --frozen --offline and npm ci --offline from local
caches. Python 3.14.10 and Node 24.22.2 were used locally. Hosted CI remains
unverified and selects Node 22. Workflow YAML and shell syntax passed locally.

Phase 01 already ran the honesty and delivery suites. The new --o7 option in
backend/scripts/verify_test.py also classifies full discovery, checks aliases
against unit nodes and includes API readiness and the Celery health task.
Unclassified files, missing required suites and unexpected skips fail the
gate. CI uses generated configuration, private tmpfs services on loopback
55432 and 56379, bounded readiness, migrations and project-specific teardown.
The browser job builds in non-demo mode before Playwright's strict-port
preview. It runs the dedicated socket project and the isolated B6 API restart
test. The previous manual workflow used development seeding and assumed
unavailable host policy. It was removed from CI. The host tests are retained
as separate release requirements in CONTRIBUTING.md.

#### Measured inventory

| Selection | Collected or discovered | Final passed | Exclusion or timing |
| --- | ---: | ---: | --- |
| Backend unit including configuration guards | 230 | 230 | 14 guards, 216 other |
| tests/test_scan_honesty.py | 5 | 5 | Top-level suite |
| tests/test_ws_delivery.py | 4 | 4 | Top-level suite |
| API readiness and Celery health | 2 | 2 | 5.40 s |
| Integration re-exports | 6 | — | Five lifecycle and one scope case already run under unit |
| test_egress_real.py | 1 | — | BLOCKED, changes host firewall rules |
| test_worker_supervisor_real.py | 1 | — | BLOCKED, creates a real job container and bridge |
| Vitest | 40 | 40 | 10 files, 5.60 s |
| Playwright demo | 4 | 4 | 49.1 s |
| Playwright ws-delivery | 2 | 2 | 19.9 s |
| Playwright integration | 1 | — | BLOCKED, live job orchestration requires unsupported network policy |
| Additional mock-api configuration | 21 | 21 | 1.2 min |
| Separate B6 Chromium application fixture | 1 | 1 | Ready before and after restart |

Default pytest discovery found 249 nodes, with 241 distinct offline passes.
Default Playwright discovery found seven tests. The mock API and B6 specs
are additional selections. Total 309 distinct passes, zero final failures,
zero runtime skips. Repeated configuration guards are counted once. The
migration and outage probes in migration_cases.py and queue_outage.py are
explicit phase-specific checks outside default discovery.

The initial backend baseline returned 403 instead of 409 in the stale
fingerprint fixture. URL edits correctly clear the approver and timestamp.
The fixture now obtains a complete approval before substituting only the
old fingerprint and verifies both denials leave the fake queue untouched.
The final combined backend batch passed 225 cases in 105.83 s after guards
and readiness. An initial mock registration reload reached a UI error once.
Two focused repeats and the clean full run passed without changing the UI,
timeouts or assertions. Keep this intermittent F2 symptom under observation.
No O8 failure reproduced.

Both final disposable projects passed teardown. A port guard refused one
immediate restart and the retry succeeded after closed connections expired.
Ruff, mypy (106 files), frontend typecheck and lint passed. Non-demo Vite
build transformed 3,297 modules. git diff --check passed. No hosted run,
privileged job, real target operation or release certification was performed.

### 2026-12-22 — O8.1 offline simulation and pipeline fixtures — PASS

- Base 4b495bd with existing edits preserved. Seven failures in the first
  11 honesty cases reproduced spawn or cleanup on inappropriate modes and
  malformed replies reaching completion. No target or real job was used.
- In backend/app/workers/tasks.py, _execute_scan now calls _offline_result
  between state transactions. Simulation takes only a job identity and mode,
  never a target or supervisor action. Pipeline checks use the in-memory
  LocalPipelineSupervisor in services/worker_supervisor.py. Both the created
  fixture identity and cleanup reply must match before completion. No fake
  container ID is persisted. Real jobs remain rejected at launch and fail
  even if queued directly. The Docker supervisor refuses simulation.
- ScanJob.is_local_fixture and the cleanup transaction distinguish new local
  work from legacy resource ownership. Cancellation and reconciliation avoid
  remote cleanup for known local fixtures. A prior resource identity still
  requires cleanup. Audit redaction retains only allowlisted coverage and
  execution-path metadata. The API retains zero generated findings for
  compatibility. This count is not a risk measurement. The detail page shows
  unavailable coverage, suppresses project findings for offline jobs and
  identifies the fake pipeline. Dashboard totals separate real completions,
  simulations and pipeline tests.
- The full worker I/O test stubs persistence and event transport and rejects
  socket, DNS, HTTP, Docker, subprocess and firewall access. The two fixture
  modes passed with zero such calls. Separate integration cases verify API
  detail, audit rows, cleanup and dashboard counts with disposable local
  storage. Normal application persistence, queue and event delivery still use
  the configured local services.
- From backend, .venv/bin/python -m scripts.verify_test --o7 collected 262
  nodes. 14 guards, 2 readiness/health and 238 remaining cases passed
  (254 distinct, including 16 honesty cases). Six aliases ran once at their
  source. The last batch took 103.08 s. Migration and teardown passed. Ruff
  and mypy --explicit-package-bases passed for app, tests and the runner
  (106 source files). git diff --check passed.
- From frontend, npm run typecheck, npm run lint and npm test passed (41 in
  10 files). A disposable locked production build transformed 3,297 modules.
  Playwright passed 23 mock-api, 4 demo and 2 ws-delivery cases. The final
  three-case mode and consent rerun is counted once. Across these runs 324
  distinct checks passed, zero final failures and zero runtime skips.
- Host Docker, nftables and live orchestration remain excluded. Fixture
  success demonstrates local control flow only. No security assessment,
  host isolation or real target coverage was exercised.

### 2026-12-22 · O8.2 · Cancellation and cleanup · PASS

- Based on 4b495bd with existing working changes preserved. Before the fix,
  the focused lifecycle and lock run had 3 failures and 12 passes. Runtime
  decisions omitted the advisory key and a cancelled pipeline could report
  cleanup complete before the handoff returned.
- Lock contract in backend/app/services/job_lifecycle_lock.py —
  acquire_job_lifecycle_lock uses one transaction-scoped PostgreSQL key per
  canonical job UUID. Writers wait before deciding cancellation or writing
  state, logs, heartbeats and receipts. Conditional writes recheck the owner
  and state after waiting. Commit or rollback releases the key. Never hold it
  over spawn, removal or event delivery. The cleanup queue uses SKIP LOCKED
  for distributing due records only and does not transition jobs.
- scan_state.transition records the obligation at claim. A cancelled claimed
  pipeline stays pending until verified release. ScanRepository.record_fixture_handoff
  stores a late ID on the cleanup row in its own transaction. The worker
  confirms removal separately. Only the matching in-memory supervisor may
  recover a fixture. Missing identity remains retryable and requires evidence
  of ownership. No host resource discovery or automatic retry scheduler tested.
- From backend, .venv/bin/python -m scripts.verify_test --o7 passed 14 guards,
  2 readiness and queue checks and 241 offline tests (81.28 s for the last
  batch). 265 collected, 6 aliases counted once, 2 host-only cases excluded
  (firewall and real job container), 257 distinct passes, zero runtime skips.
  Disposable migration, connection identity and teardown passed.
- After test-only additions, reran the disposable runner with pytest targeting
  tests/unit/test_scan_lifecycle_concurrency.py and tests/unit/test_job_lifecycle_lock.py.
  14 guards and 15 focused cases passed (6.32 s focused), zero skips. Separate
  sessions and event barriers covered stale claim, duplicate delivery, late
  completion, late ID, wrong owner, failed removal and retry, unrelated job
  progress and rollback. Fake resources only. Ruff, mypy --explicit-package-bases
  (106 files) and git diff --check passed.

### 2026-12-22 · O8.3 · Durable cleanup retries

- Based on 4b495bd with earlier working changes retained. The initial focused
  run reproduced three failures (89 passed). Immediate cancellation and stale
  reconciliation left successful cleanup pending. No periodic consumer existed.
- The single development Compose worker embeds Celery Beat. The cleanup-due
  entry dispatches app.workers.tasks.cleanup_due every 90 seconds, expires
  after 85 seconds and uses a 75-second async budget. cleanup_tick reconciles
  at most three stale jobs and processes at most three due rows. PostgreSQL
  remains authoritative if the temporary Beat schedule is lost. Run only one
  scheduler for this deployment. No privileged profile was enabled.
- scan_state.transition retains the claim and terminal obligation. Cancellation
  and reconciliation use cleanup_after_commit to target that job through
  process_pending_cleanup. Each attempt uses SKIP LOCKED, a 20-second resource
  timeout and a separate commit. An interrupted transaction releases its claim.
  Failure schedules 30, 60, 120, 240, 480 then 900 seconds, checked at the
  next tick. Completed records leave the due set. Cleanup is repeatable after
  a lost acknowledgement, with verified discovery before reporting absence.
- SupervisorService.stop_and_remove_container checks ownership labels and
  confirms an empty second lookup. A missing ID needs job-bound confirmation.
  Offline fixtures never trigger host discovery. Unknown ownership remains
  pending. Firewall deletion requires a matching table receipt or a successful
  structured inventory proving absence. A failed lookup cannot confirm it.
- API job responses expose status and attempt count. LiveScanPage polls pending
  cleanup every 15 seconds and reports failed attempts separately from job
  status. No raw cleanup error is sent. The full gate caught a lost supervisor
  failure category during redaction. A fixed message preserves the category
  and tests check that fixture details stay private.
- PASS. Focused follow-up passed 101. The first full offline batch had
  251 passes and the one message regression described above. A subsequent
  attempt stopped at the 55432 port guard. After waiting, from backend,
  .venv/bin/python -m scripts.verify_test --o7 passed 14 guards, 2 readiness
  and health tests and 252 offline cases (84.11 seconds), 268 distinct passes,
  no runtime skips. Of 276 collected, six aliases ran at their source and two
  host tests were excluded. Migration, service identity and teardown passed.
  Ruff passed including firewall/app.py. mypy --explicit-package-bases passed
  for app, tests and scripts/verify_test.py (106 files). git diff --check passed.
- From frontend, npm run typecheck, npm run lint and npm test passed (42 tests,
  ten files). A disposable non-demo npm run build transformed 3,297 modules
  and produced 1,472,255 bytes. Fake clients and mocked subprocesses only.
  Restart coverage used interrupted sessions and a fresh consumer against
  persisted rows. Celery task registration and eager dispatch were checked.
  Live Beat timing, real host cleanup and firewall changes were not exercised.

### 2026-12-22 · O8.4 · Interrupted job recovery

- Based on 4b495bd with pre-existing edits retained. O8.3 already scheduled
  cleanup_tick every 90 seconds. Extended that task rather than adding a
  scheduler. API startup and worker_ready run the bounded database pass and
  defer resource work to the existing consumer. If the broker is unavailable,
  periodic work resumes when delivery returns. No recovery path republishes
  a job.
- scan_reconciliation.reconcile_stale_scans considers up to three running
  jobs, three uncertain queued jobs and three abandoned obligations per pass.
  scan_state.transition checks state, owner, start time, original heartbeat
  and the strict 120-second cutoff in the conditional write. Busy jobs and
  expired heartbeat snapshots wait for a fresh pass. Only the winning
  transaction records the interruption and terminal event.
- Unclaimed jobs without a heartbeat or update for over 15 minutes move to
  dispatch_review within queued status. This conservative default is a
  manual hold, not evidence of failed execution. An old delivery cannot
  claim the job. A head can inspect history and abort the held record.
  LiveScanPage polls queued jobs and shows the hold or stale interruption
  separately from cleanup. Stranded awaiting_terminal rows for terminal or
  missing jobs become pending, retaining known resource IDs. No absence is
  inferred from missing data.
- Initial regression run had 2 failures and 19 passes. A subsequent run
  caught an expired ORM heartbeat in an existing test. After correction,
  48 focused tests passed. The outage case was then strengthened to interrupt
  ScanLaunchService after the enqueue intent committed and the fake broker
  refused delivery. Clock-controlled tests use independent PostgreSQL
  sessions, concurrent recovery calls and fresh clients after interruption.
- Frontend npm run typecheck, npm run lint and npm test passed (43 tests,
  10 files). Disposable non-demo npm run build transformed 3,297 modules,
  producing 1,472,681 bytes. Backend Ruff and mypy --explicit-package-bases
  passed for app, tests and scripts/verify_test.py (106 files).
- PASS. From backend, .venv/bin/python -m scripts.verify_test --o7 passed
  14 guards, 2 readiness and Celery health tests, and 255 offline cases in
  the final batch (90.70 seconds). Of 279 collected, 271 distinct checks
  passed, six aliases ran once at source, two privileged host cases were
  excluded and no runtime tests skipped. Migration, connection identity,
  teardown and git diff --check passed. Restart and broker failure were
  simulated. No host firewall, live job container or real target was used.

### 2026-12-22 · O8.5 · Privileged service exposure

- Based on 4b495bd with earlier edits retained. The initial focused run had
  74 passes and two failures covering unrestricted rule submission and
  missing readiness. The public firewall contract no longer accepts, returns
  or deletes rule text. No firewall mutation command remains in firewall/app.py.
- The only management operation is GET /jobs/{job_id}/rules/absence. It
  accepts a canonical nonzero UUID and an operation-specific HMAC bound to
  the full UUID. It rejects bodies, extra parameters, malformed credentials
  and reuse across jobs. The supervisor uses a separate FIREWALL_AUTH_SECRET
  and an explicit FIREWALL_URL. Neither has a working default. The ordinary
  service token cannot authenticate firewall requests.
- Legacy table names truncate job identities. A matching name cannot prove
  ownership and is never deleted. A present table, failed inventory or
  missing service leaves cleanup unverified. SupervisorService.require_cleanup
  checks the pending obligation, terminal job and container identity before
  resource access. Resource label checks still apply. Rule installation is
  unavailable. The authenticated supervisor /ready returns 503 with isolation
  unverified even if a policy mock passes. API readiness still covers only
  PostgreSQL and Redis.
- Rendered both Compose manifests using docker compose config in a temporary
  project with generated values. Default services were backend, worker,
  postgres and redis. Only the explicit privileged profile contained the
  sidecars. Neither had published ports. No default service received the
  firewall credential or Docker socket. Removed NET_RAW and the host gateway
  alias. Firewall image binds to loopback only. No supervisor-to-host route
  is configured or assumed to exist. No privileged service was deployed.
- PASS for offline O8.5. From backend, .venv/bin/python -m scripts.verify_test
  --o7 collected 286 and passed 278 distinct checks (14 guards, two readiness
  and queue checks, 262 offline cases in 85.25 seconds). Six aliases counted
  at source, two host-only cases excluded, zero runtime skips. Disposable
  migration, identity checks and teardown passed. Ruff including firewall/app.py,
  mypy --explicit-package-bases for 106 backend files, and git diff --check
  passed. All firewall inventory and managed job resource calls were fakes.
  Live isolation, host permissions and reachability remain unverified.

### 2026-12-22 · O8.6 · Revocable authorization

- Based on 4b495bd with previous working changes retained. The seven new
  delivery scenarios failed before the change and passed after it. The
  subsequent focused backend run passed 104 checks including a paused
  handoff and REST and socket membership revocation.
- app/api/dependencies.active_session validates cookie expiry, revocation and
  the current active account. app/security/project_access.visible_project_ids
  and has_project_access share the head, owner and member read policy across
  job detail, lists, totals and sockets. Sockets check again on reconnect,
  periodic validation and before forwarding an event for that job. The
  withdrawal fixture sees HTTP 200 then 403 and socket 4403 before the next
  frame and again on reconnect, with one subscription.
- ScanLaunchService checks current roles and applies the lower scope/profile
  concurrency ceiling, saved duration, rate and module restrictions. An
  excessive stale request is rejected, never silently adjusted. Project
  locking serializes claims and settings changes. A reduced aggregate ceiling
  prevents the next claim while another job consumes capacity.
- services/projects.job_denial_reason checks project state, exact approval
  snapshot including approval time, revision and URL fingerprint, current
  creator and approver roles, configuration and elapsed budget. Risky consent
  is bound to confirmed launch settings and the saved profile timestamp.
  Queued age uses creation time and running time uses the start timestamp.
  Old records lacking required authorization evidence fail closed.
- workers/tasks._stop_if_revoked rechecks at claim, before fixture work,
  heartbeat and completion. Revocation uses the existing aborted state with
  stage authorization_revoked, a cleanup record and a scan.denied audit event
  with a restricted reason code in the same transaction. Request rejections
  use controlled log messages. The supervisor reuses the decision. Historical
  access follows current membership. Head cancellation and pending cleanup
  remain possible after approval withdrawal.
- PASS. From backend, .venv/bin/python -m scripts.verify_test --o7 collected
  296 entries. 288 distinct tests passed (14 guards, two readiness and queue
  checks, 272 offline cases in 95.67 seconds). Six aliases counted once at
  source, two host-only tests excluded and zero runtime skips. Disposable
  migration, identity and teardown passed. Ruff, mypy --explicit-package-bases
  (107 files) and git diff --check passed. The denial cases asserted zero
  resolver, external HTTP, Docker and fixture spawn calls. No live target,
  privileged deployment or host policy verification was performed.

### 2026-12-22 · O8.7 · Audit chain ordering and verification

- Baseline 4b495bd with prior working changes retained. Three new regressions
  failed before the fix and the existing audit endpoint test passed. Parallel
  transactions could select the same tail. With autoflush disabled, consecutive
  service calls in one transaction could also reuse a predecessor.
- All application writers call AuditService.record. AuditRepository.get_latest_hash_chain
  takes a single PostgreSQL transaction advisory lock in the two-integer key
  space, separate from the per-job locks. This works even when no row exists.
  The next statement reads the tail under READ COMMITTED after any wait.
  Writers reject fixed snapshots. The audit insert is flushed immediately.
  The caller owns the commit or rollback together with the business change.
  Acquire business locks before appending and end the transaction promptly.
- Canonical traversal is ascending UTC timestamp, then ascending UUID.
  Pagination and tail selection use the reverse. New timestamps advance by
  at least one microsecond over the stored tail even if the clock goes back.
  The original GENESIS seed, stored details and hash format remain unchanged.
  This is a logical append order, not a guarantee of wall-clock accuracy.
- GET /api/v1/audit-logs/verify requires a current head session. It streams
  one SELECT snapshot without writing. A valid empty chain has checked = 0.
  A discontinuity stops the check at the first mismatching one-based position,
  included in checked. The response contains only status, checked and
  first_discontinuity. No payloads, identifiers, hashes or credentials appear.
- For a legacy mismatch, preserve the original database and investigate the
  affected range against independently retained evidence. Do not rehash,
  reorder or delete records. Later appends continue from the stored tail
  without hiding earlier discrepancies. Tied legacy timestamps, historical
  forks or changed actor references can produce a mismatch. It does not
  establish the cause. A valid result means the stored links agree. It cannot
  prove completeness, detect every truncated suffix or prevent a privileged
  administrator from replacing history and recomputing the chain.
- PASS. From backend, .venv/bin/python -m scripts.verify_test --o7 collected
  300 entries. Of these, 292 distinct tests passed (14 guards, two readiness
  and queue checks, 276 offline cases in 102.67 seconds), six aliases counted
  at source, two privileged host checks excluded, zero runtime skips. Migration,
  connection checks and teardown passed. The first focused rerun passed six
  with deprecation warnings. Replaced the deprecated restricted flush. After
  the 55432 guard stopped an immediate retry, waited and reran the audit cases
  with SQLAlchemy deprecations as errors. Seven passed, 12 unrelated cases
  deselected, no warnings. Tests used six independent writers, two appends in
  one transaction, rollback, an empty chain, a synthetic tied legacy fork,
  read-only transactions, role checks and rejection of stale snapshots.
  Ruff, mypy --explicit-package-bases (107 files) and git diff --check passed.

### 2026-12-22 · O8.8 · Local application and O7 rerun

Base `4b495bd230ac3809028697dd75df191386deef51` plus working-tree edits,
including untracked tests. Disposable copy with no existing environment files.
Locked installs used `uv sync --frozen --offline` and `npm ci --offline` with
Python 3.14.10 and Node 24.22.2. Hosted CI was not run.

- `backend/scripts/verify_browser.py::serve` seeds one completed
  orchestration_test and its cleanup record on initial startup only.
  `scripts/b6/application.spec.ts::pipelineHistory` checks dashboard counts,
  the badge, explicit non-assessment completion text, completed cleanup,
  unavailable coverage and zero dispatches for the same job after reload
  and Uvicorn restart. The unrelated developer had an empty list, zero
  pipeline count, direct 403 and no badge. The first assertion incorrectly
  expected the 404 panel for a 403. Correcting the test to require the
  existing error panel passed. Final `python -m scripts.verify_test --b6`
  used Vite preview proxying to loopback Uvicorn and Chromium 159.0.8154.6.
  One combined test passed with no skips, including the original wizard,
  six settings, audit, findings unavailable and both logouts. Synthetic
  history only, no job submission or real target.
- `--o4` timed out in the restricted terminal. The isolated retry passed
  73 mocked checks plus 14 guards. Compose rendering confirmed loopback API,
  no privileged services by default and Docker socket only on the opt-in
  supervisor. These overlap O7 and are not added to the totals.
- `python -m scripts.verify_test --o7` collected 300 entries. Six aliases
  were counted at source. 292 distinct passed including 14 guards, two
  API readiness and Celery health tests, 256 other unit cases, 16 scan
  honesty and four WebSocket delivery cases. The last 276 took 109.64 s.
  Disposable readiness, migration, database identity, Alembic head,
  authenticated Redis and project teardown passed. Ruff passed and mypy
  found no issues in 108 files including the browser runner.
- Frontend typecheck and lint passed. Vitest passed 43 tests in 10 files.
  Playwright 1.65.2 discovered seven tests in five files before copying
  the separate mock suite. Non-demo Vite build transformed 3,297 modules
  in 1.06 s.
- System Chromium 156.0.8078.47 passed demo 4/4, ws-delivery 2/2
  (19.4 s) and mock-api 23/23 on final selections. In the first two
  ws-delivery runs one case each missed the 5 s first-log deadline,
  first origin then /api/v1/. Chromium 159 passed both (16.7 s).
  A Chromium 159 mock run overlapping B6 timed out waiting for the
  projects view in the concurrent 401 test (22 passed, one failed).
  Sequential system Chromium reruns passed without changing deadlines.
  First log / reconnect times were 4531.5 / 1017.5 ms for origin and
  3779.0 / 1018.4 ms for /api/v1/. Timing variability remains unresolved.
- O8.8 application and offline O7 PASS, zero runtime skips. O8 overall
  PARTIAL. Two backend checks remain blocked, test_egress_real.py requires
  host firewall changes and test_worker_supervisor_real.py requires a real
  job container and bridge. Playwright integration remains excluded because
  live orchestration lacks supported network policy. Host isolation is
  unverified. Only the local-only CLI is eligible next. No privileged
  service was started.

### 2026-12-22 · L1 · Linux management CLI · PASS

Base `4b495bd230ac3809028697dd75df191386deef51` plus existing local edits.
No prior CLI package existed. Added `cli/pyproject.toml`, `cli/uv.lock`,
`cli/src/aegis_cli/__init__.py`, `cli/tests/test_management.py` and
`cli/README.md`. The wheel exposes `aegis_cli:app` as `aegis`. The trusted
checkout is selected by absolute AEGIS_ROOT, platformdirs user config or
editable source location. The B1 development core is postgres, redis and
backend. The browser dashboard runs separately.

- Python 3.14.10, uv 0.13.13. Initial online installs stalled and a clean
  cache download timed out. Resolved with cached compatible Pygments 2.21.0
  and Ruff 0.17.7 in the CLI lock. From cli/, uv lock --check --offline,
  uv sync --frozen --offline, Ruff check and format check passed.
  Pytest passed 14 tests, zero skips in 1.19 s.
- uv build --wheel --offline produced aegis_management-0.1.0-py3-none-any.whl
  (4,685 bytes). In a fresh temporary environment, uv sync --frozen --offline
  --no-dev --no-install-project installed runtime dependencies. uv pip install
  --offline --no-deps installed the wheel. uv pip check passed for 20 packages.
- From outside the repository, --help, --version (aegis 0.1.0), headless
  dashboard and doctor exited 0. Doctor used the local Docker Compose v2
  renderer and read-only project status with copied manifests, generated
  settings, a unique project and spaces in the checkout path. An initial
  status probe reached an unrelated ready listener on loopback port 8000.
  The corrected status skips the probe unless the selected backend is running.
  Both final status formats returned 5 with all services absent, API
  not_checked and JSON ok=false. No response bodies or settings were logged.
- Fakes covered healthy and unavailable API, degradation, missing Docker,
  timeouts, unsafe configuration, arbitrary arguments and two start/stop
  calls each. No live start, stop, graphical launch, worker, privileged
  service or volume change was performed. Live lifecycle remains unverified.
  O8 host isolation remains partial. No dependent phase started.

### 2026-12-23 · L2 · Single-origin compiled dashboard · PASS

Base `4b495bd230ac3809028697dd75df191386deef51` plus existing local edits.
Verification spanned December 22–23, 2026. Development Compose remains separate.

- `compose.release.yaml`, `Dockerfile.release` and its ignore file build
  a non-root local API with compiled dashboard assets. PostgreSQL and Redis
  have named volumes and an internal data network. The database initializes
  a non-admin migration and application role via `backend/release-init.sql`.
  `backend/app/release.py::dashboard` preserves API 404 JSON and serves React
  history paths. The release branch in `useWebSocket` follows the page host,
  port and scheme. The browser initially attempted an external font request.
  The test blocked it. Inter and JetBrains Mono are now bundled by npm.
- `bash scripts/verify-release.sh` passed one end-to-end run with no skips
  on Chromium 159.0.8154.6. Locked npm build transformed 3,297 modules in
  2.41 s with a chunk size warning. The isolated runtime used BuildKit
  contexts with locally compiled assets and frozen Python 3.14 packages.
  The original cold Docker builder downloads were slow and the full
  registry-backed builder path remains UNVERIFIED.
- Docker reported exactly one host publication, 127.0.0.1:38095 to 8765/tcp.
  All three processes ran as non-root. No data ports, privileged sidecars,
  socket mounts or source binds. The browser verified a generated login,
  Secure cookies, HttpOnly session, CSRF denial (403), SPA hard reload,
  JSON errors, a real Redis event through the authenticated WebSocket and
  its exact UI row, and zero external requests. The first socket assertion
  omitted the scanner prefix and was corrected to check the full row and frame.
  The test checked compiled files for generated service credentials and
  browser storage for the password and cookie values.
- Stop left zero running services. Forced recreation retained the synthetic
  job, session and Redis marker. UI logout succeeded and /auth/me returned
  401. Follow-up inventory found zero project containers, networks or volumes
  after disposable teardown. No assessment, live target or privileged service.
- Frontend typecheck, lint and 43 Vitest tests in ten files passed. CLI
  Ruff, formatting and 15 tests passed. No runtime skips. Installed wheel
  0.2.0 passed uv pip check (20 packages) and doctor in development and
  release modes, including a changed port. On a separate disposable stack
  CLI release status reported all three running and ready on port 52989,
  dashboard matched, and CLI stop left zero running. The CLI start argument
  test used fake subprocesses. The live test started Compose directly.
  Backend release module Ruff and shell syntax passed.
- See `cli/README.md` for first-run credential creation and port selection.
  No production accounts are seeded. Privileged host isolation remains
  outside this phase. No deployment or dependent phase started.

### 2026-12-24 · S1 · Offline report import contract · PASS

Base `4b495bd230ac3809028697dd75df191386deef51` with existing local edits.
`app/api/v1/routers/projects.py::preview_report_import` uses the existing
session, CSRF and get_writable_project policy. The endpoint streams at
most 65,536 bytes and assigns fixture provenance from authorized IDs.
`app/services/report_import.py::parse_fixture` accepts only synthetic
v1 JSON with 1–64 closed-vocabulary rows. It returns immutable normalized
observations, warnings, exact-byte SHA-256, parser version, unavailable
coverage and explicit exclusion from real metrics. See docs/report-import.md.
No persistence, execution, UI, CLI or schema changes were needed.

- Python 3.14.10. The 26 focused tests in tests/unit/test_report_import.py
  passed in 0.30 s with generated test configuration and file, subprocess,
  socket, DNS and database operations blocked during parsing. Cases include
  exact bounds, empty and malformed data, duplicate keys and observations,
  conflicting severities, future versions, spoofing, commands, URLs,
  references, archives and invalid encodings.
- From backend/, python -m scripts.verify_test --o7 collected 327 nodes.
  319 distinct passed (14 guards, two readiness and queue checks,
  282 other unit, 17 honesty and four delivery). The last 303 passed in
  101.97 s. The focused tests are included in that total. Six aliases
  counted at source, zero runtime skips. Host firewall and real job
  container/bridge tests excluded, as required by the offline gate.
  Disposable readiness, migration, connection identity and teardown passed.
- tests/test_scan_honesty.py::test_fixture_preview_is_authorized_and_never_counts_as_a_scan
  verified repeatable HTTP 200, CSRF and access denial, 401 after session
  removal, streamed 413, 415 and sanitized 422. PostgreSQL contained zero
  jobs and zero findings after previews. Dashboard counters were unchanged.
- Ruff passed. Strict mypy passed for 110 files. A generated observation
  normalized INFO to info with label "Label missing", source index 0 and
  synthetic=true. No target, scanner, AI service or privileged component used.

### 2026-12-24 · S2 · Offline inventory preview · PASS

Base `4b495bd230ac3809028697dd75df191386deef51` plus existing working edits.
S1 rejected both synthetic inventory samples before implementation. Extended
`app/api/v1/routers/projects.py::preview_report_import` and the existing
`app/services/report_import.py` contract. The server binds actor and project
from get_writable_project. `app/services/inventory_import.py::parse_inventory`
accepts restricted Nmap XML 1.05 and httpx JSON Lines. Expat disables parameter
entities and rejects DTDs, external references, entity declarations, processing
instructions and unknown markup. Repeated assets merge in order. Host mismatch
flags survive later matching rows. No DNS, tool execution or evidence storage.

- Both examples in docs/report-import.md parsed successfully. Nmap produced
  one asset and httpx two, one of which required review for the selected
  synthetic hostname. Both returned unavailable coverage and metrics disabled.
- Generated, guarded test environment. Python 3.14.10 pytest on
  tests/unit/test_report_import.py passed 57 tests in 0.26 s, including 31
  new cases under file, network, database and process guards. Ruff passed.
  Strict mypy passed for 111 files. git diff --check passed.
- From backend/, `.venv/bin/python -m scripts.verify_test --o7` collected
  359 nodes. 351 distinct passed, including 14 guards, two readiness and
  health checks, 313 other unit, 18 honesty and four socket tests. The last
  335 passed in 101.41 s. Focused cases included. Six aliases counted once
  at source, zero runtime skips. Host firewall and real job container/bridge
  checks excluded. Disposable migrations, connections and teardown passed.
- tests/test_scan_honesty.py::test_inventory_preview_never_creates_vulnerabilities
  verified authorized 200 responses for both formats, unknown project 404,
  sanitized malicious XML 422, unchanged dashboard totals and zero PostgreSQL
  findings and jobs. Inventory is synthetic preview only. No scanner, live
  target, AI service, privilege or schema change. No dependent work started.

### 2026-12-24 · S3 · Saved ZAP JSON preview · PASS

Base `4b495bd230ac3809028697dd75df191386deef51` plus existing local edits.
S1 previously rejected the ZAP site envelope. The existing project preview
now dispatches JSON via `app/services/zap_import.py::parse_json_preview`
with the authorized IDs and saved project URL. The immutable preview in
`app/services/report_import.py` groups instances under the alert reference,
retains source confidence, nullable risk and sanitized remediation, and
returns generated evidence pointers only. Limits are one site, 65,536 bytes,
64 alerts and 64 instances total. No persistence, execution or metrics changes.

- Generated local fixtures only. 72 parser tests passed in 0.31 s, including
  15 new ZAP cases under the existing I/O guards. The first markup test found
  a missing paragraph separator. Corrected the plain-text conversion and
  reran without changing the expected result. The example in docs/report-import.md
  returned one group and two instances with the numeric path segment redacted.
- `tests/test_scan_honesty.py::test_zap_preview_redacts_before_serialization`
  checked 200 preview and 422 rejection, CSRF-authenticated project context,
  stable positional locator, duplicate warning, missing risk, unknown
  confidence, no canary in response, warnings or captured logs, and zero
  database jobs or findings. Unsupported markup or suspected credentials
  redact the solution. Free-text filtering remains heuristic.
- Python 3.14.10, Ruff and strict mypy (112 files) passed. From backend/,
  `.venv/bin/python -m scripts.verify_test --o7` collected 375 entries.
  367 distinct passed (14 guards, two readiness and health checks, 328
  other unit, 19 honesty and four socket cases). Last 351 in 104.07 s.
  Focused tests included. Six aliases counted at source, zero runtime skips.
  Host firewall and real container/bridge checks excluded. Disposable
  migration, connection checks and teardown passed. git diff --check passed.
  No ZAP process, external target or AI service was used.

### 2026-12-24 · S4 · Saved Nuclei HTTP JSONL preview · PASS

Base `4b495bd230ac3809028697dd75df191386deef51` plus existing local edits.
The previous httpx JSONL reader rejected a synthetic Nuclei row. Added
`app/services/nuclei_import.py::NucleiReader` to the authorized project
preview with explicit `application/jsonl` dispatch. Existing httpx dispatch
remains unchanged. ZAP and Nuclei share the location sanitizer in
`app/services/report_import.py`. Limits are 65,536 bytes per document,
8,192 bytes per line and 64 input lines including errors and duplicates.

- Python 3.14.10. Generated test configuration and 87 focused parser tests
  passed in 0.38 s, including 15 new blocked-I/O cases. Huge records did
  not reach the decoder. Unsupported severity, malformed UTF-8, repeated
  records, exact bounds and hard rejection of excess input were exercised.
  The example in docs/report-import.md serialized identically in a single
  chunk, one-byte chunks and 13-byte chunks. It returned one synthetic
  observation, malformed line 2, duplicate line 3, partial status,
  unavailable coverage and metrics disabled.
- `tests/test_scan_honesty.py::test_nuclei_partial_preview_is_repeatable_and_excluded`
  checked identical API response bytes across chunk boundaries, omission of
  generated sensitive fields from output and logs, 413 and 422 responses,
  unchanged dashboard counters and zero jobs and findings.
- From backend/, `.venv/bin/python -m scripts.verify_test --o7` collected
  391 entries. 383 distinct passed (14 guards, two readiness and health
  checks, 343 other unit, 20 honesty and four socket cases). Last 367 in
  110.27 s. Focused tests included. Six aliases counted at source and zero
  runtime skips. Real firewall and container/bridge checks excluded.
  Disposable migrations, connections and teardown passed. Ruff and strict
  mypy (113 files) passed. git diff --check passed.
- No Nuclei invocation, template fetch, target contact or persistence.
  Preview only. No dependent phase started.

### 2026-12-24 · S5 · Offline source and secret preview · PASS

- Working tree based on 4b495bd. Before S5, the JSON preview rejected
  Semgrep, Gitleaks and SARIF fixtures. The authorized preview now uses
  source_import.normalize_source and SourceObservation for Semgrep JSON,
  redacted Gitleaks summaries and shared SARIF 2.1.0. See report-import.md.
- 104 focused parser tests passed, including same-location results from
  both tools, explicit rename metadata, missing lines, escaping paths,
  unredacted fields and I/O guards. The new honesty test checked HTTP
  200 and 422, all mapped tables in the disposable schema, captured logs
  and local report and AI samples. No marker, findings or jobs persisted.
- From backend/, `.venv/bin/python -m scripts.verify_test --o7` collected
  409 entries. Six aliases counted at source, 401 distinct passed (14
  guards, two readiness/health, 360 other unit, 21 honesty and four socket
  tests). The final 385 took 131.82 s. Zero runtime skips. Two host tests
  excluded for firewall changes and a real job container/bridge.
  Disposable migration, connections and teardown passed.
- From the repository root, `bash scripts/verify-release.sh` passed twice
  with Chromium 159.0.8154.6. The second run also checked backend logs.
  No marker in preview, Findings or Reports pages, browser storage or API
  logs. Both screens correctly reported unavailable. Disposable teardown
  passed. Report and AI checks cover synthetic projections only. There is
  no live generation or model delivery path in this checkout.
- Ruff, mypy (114 files), ESLint and Prettier on the release test and
  git diff --check passed. No tool execution against targets or AI calls.

### 2026-12-24 · S6 · Offline dependency evidence · PASS

- Working tree based on 4b495bd. Both formats initially returned Invalid
  fixture fields. The authorized JSON preview now routes Trivy schema 2
  and Dependency-Check schema 1.1 to dependency_import.normalize_dependencies.
  DependencyPreview separates inventory and reported issues. See report-import.md.
- 112 focused parser tests passed in 0.44 s. Generated fixtures under I/O
  guards covered multiple advisories, aliases, distinct ecosystems and versions,
  unknown versions, missing and multiple fixes, empty issues, incomplete
  reports and invalid input. No downloads, installations or scanner calls.
- tests/test_scan_honesty.py::test_dependency_preview_keeps_inventory_out_of_findings
  verified both authenticated responses, project and actor provenance,
  unavailable coverage, metrics exclusion and zero saved jobs and findings.
- From backend/, `.venv/bin/python -m scripts.verify_test --o7` collected
  418 entries. Six aliases counted at source. 410 distinct passed (14
  guards, two readiness/health, 368 other unit, 22 honesty, four socket).
  Final 394 in 108.03 s. Focused tests included. Zero runtime skips.
  Two host tests excluded for firewall changes and real container/bridge.
  Disposable migrations, connections and teardown passed. Ruff, mypy
  (115 files) and git diff --check passed. No dependent phase started.

### 2026-12-24 · S7 · Offline TLS and configuration evidence · PASS

- Working tree based on 4b495bd. Before S7 both testssl.sh JSON shapes
  were rejected and the preview did not support Lynis text. Added
  configuration_import.normalize_testssl and parse_lynis, the shared
  ConfigurationObservation and dispatch through the existing project preview.
  Format limits and date semantics are in report-import.md.
- From backend/, generated a temporary guarded test configuration and ran
  `.venv/bin/python -m pytest -q tests/unit/test_report_import.py --tb=short -x`.
  The initial API fixture omitted /projects and returned 404. Corrected
  the test URL. Final run passed 124 tests in 1.09 s, including 12 S7
  cases, zero skips. Ruff passed and mypy passed on 116 files.
- Tests blocked external I/O, covered expiry, absent dates, warnings,
  suggestions, unknown categories, locale variants, conflicting sources,
  hostname suppression and skipped checks with misleading OK labels.
  The in-process router test used synthetic writable-project access and
  checked 200, 413 and 422. No live authorization, database, browser or
  full O7 service run in this connection-free phase. No scanner execution
  or host changes. git diff --check passed.

### 2026-12-24 · S8 · Offline importer acceptance · PASS

- Working tree based on 4b495bd. Added tests/unit/test_import_contract.py,
  shared tests/import_support.py and an offline --s8 branch in scripts/verify_test.py.
  See docs/report-import.md for fixture provenance, compatibility table,
  exact warnings and limits. All fixture bytes are synthetic.
- Before correction, Gitleaks, Nuclei, Lynis and flat and grouped testssl.sh
  accepted a synthetic future schema declaration. Added reject_schema_version
  and regression cases for each path. Kept tool-version metadata separate.
  Corrected the new ZAP expected confidence for code 3 to high after checking
  the original regression and mapper. No ZAP behavior changed.
- From backend/, `.venv/bin/python -m scripts.verify_test --s8` passed 167
  tests in 0.90 s (43 contract and 124 existing, zero skipped). Each input
  replayed twice under Python I/O guards. Across 42 distinct contract inputs,
  12 accepted, 3 partial and 27 rejected. The 15 previews contained 12
  observations, 3 dependency inventory rows and 6 warnings. No services,
  downloads or scanner invocations. Ruff, mypy (118 files) and git diff --check
  passed. Browser, live service and host isolation checks outside S8.

### 2026-12-24 · D1 · Store findings with provenance · PASS

- Working tree based on 4b495bd. Inspected Finding, FindingEvidence,
  ScanArtifact and ScanJob. The previous head b7d2e91a4c83 supported
  preview only. New single head d1a674b39e20 adds import batches,
  immutable observations, scoped references and redaction restrictions.
  No historical revision edited. Updated the two cleanup test head guards.
- Project routes reuse preview parsing and the existing project access
  dependencies. import_batch.store_import uses one transaction and a
  unique project, digest and parser version key. Potential findings have
  no job. Typed projections exclude raw evidence. The frontend maps
  separate project import and finding contracts. See docs/report-import.md.
- Backend .venv/bin/python -m scripts.verify_test --b2 passed 14 guards
  and 4 migration cases, including fresh and populated prior schemas,
  retained finding, repeat upgrade, empty-copy rollback, immutable writes,
  forbidden evidence keys and a cross-project foreign-key denial.
- Backend --o7 collected 475 including six aliases. 467 distinct passed
  (14 guards, two readiness/health, 423 other unit, 24 honesty and four
  WebSocket tests). Final 451 in 130.97 s, no runtime skips. Host firewall
  and real job container/bridge tests excluded. The guards overlap --b2.
  Generated fixtures covered all 12 adapters, concurrent duplicate posts,
  partial results, CSRF, foreign reads/writes, separate project IDs,
  redaction and unchanged job/artifact counts. Ruff and mypy (121 files)
  passed. git diff --check passed.
- Frontend npm run typecheck, npm run lint and npm test passed (10 files,
  44 tests, zero skipped). Fixed an unsupported MSW test option by sharing
  existing setup. Changed frontend files passed Prettier. Root
  bash scripts/verify-release.sh passed the locked production build and
  Chromium 159.0.8154.6 checks against the migrated local API. The
  authenticated browser request replayed the same stored batch and
  finding after service recreation. No marker in the response, browser
  storage, checked screens or API logs. All disposable teardowns passed.
- Synthetic sanitized fixtures only pending D3. No global findings UI,
  scanner, live target or AI work. No dependent phase started.

### 2026-12-24 · D2 · Correlate imported observations · PASS

- Working tree based on 4b495bd. D1 stored separate issue observations
  without grouping. Alembic head remains d1a674b39e20. Added read-only
  services/correlation.py, project finding-groups API and frontend
  findingsService.listGroups. No migration or source observation writes.
  See docs/report-import.md for policy, fixture mappings and expected groups.
- Five focused tests passed in 0.32 s, including 24 permutations, project
  separation, aliases, conflicting ratings, source locations, versions
  and uncertain identities. Authenticated tests cover repeat imports,
  same title on two hosts, stable pagination, unchanged finding counts
  and foreign-project denial.
- Backend .venv/bin/python -m scripts.verify_test --o7 collected 481 entries.
  Six aliases, 473 distinct passed (14 guards, two health/readiness, 428
  other unit, 25 honesty, four socket). Final 457 in 124.17 s with three
  warnings whose text the runner suppresses. Zero runtime skips. Firewall
  and real job container/bridge excluded. Disposable teardown passed.
  Ruff and mypy (123 files) passed. Frontend npm run typecheck, npm run
  lint and npm test passed (10 files, 45 tests, zero skips). Prettier on
  both changed service files and git diff --check passed.
- Synthetic mapping scope only. Redacted web evidence remains separate
  for review. Grouping currently loads one project's issue rows before
  paging. No live target, privileged service, AI or downstream phase work.

### 2026-12-24 · D3 · Evidence protection and retention · PASS

- Working tree based on 4b495bd. A generated marker in allowed rule and
  path fields reached both preview and storage projection before D3.
  services/evidence.py centralizes the typed projection, checks on read,
  channel restrictions and lifecycle status. The project API now uses
  UUID references and bounded reads. Read policy is unchanged. Chosen
  defaults are 30 days from import and explicit owner/head deletion.
  Migration d3b5a4c82f10 follows d1a674b39e20. See docs/report-import.md.
- Backend .venv/bin/python -m scripts.verify_test --b2 passed 14 guards
  and four migration cases including retention backfill, empty rollback,
  denied unaudited mutation and fresh schema. --s8 passed 167 tests.
  Final --o7 collected 497 entries including six aliases. 489 distinct
  passed (14 guards, two readiness/health, 443 other unit, 26 honesty,
  four WebSocket). Final 473 in 149.74 s with six warnings whose text the
  runner suppresses. Zero runtime skips. Two host tests excluded for real
  firewall and job container/bridge. Suites overlap. Ruff and mypy passed
  (125 files). git diff --check passed.
- Generated fixtures covered all 12 adapters, blocked metadata, retained
  locators, channel samples, access logging, foreign and member denials,
  owner/head deletes, expiry, replay, audit rollback and repeated deletion.
  Frontend npm run typecheck, npm run lint, Prettier on changed files and
  npm test passed (46 tests in 11 files, zero skips). React rendered
  plain and highlighted markup as escaped text. Root bash scripts/verify-release.sh
  passed twice including the production build, Chromium 159.0.8154.6,
  migrated local API, no-store, query rejection, log check, 403/204/410,
  restart and tombstone. Disposable teardowns passed.
- Export, snapshot and AI coverage is local projection only. No live AI
  call or real target. Expiry is an access cutoff. Explicit deletion
  clears the active payload, not historical backups. Arbitrary sensitive
  data disguised as valid metadata cannot be reliably recognized.

### 2026-12-24 · D4 · Finding history and regressions · PASS

- Working tree based on 4b495bd. Migration d4a6f2b50c13 follows d3b5a4c82f10.
  FindingTransition and finding_history.decide serialize reviewed changes by
  finding and revision. Owner or head writes, project reader history, explicit
  rationale codes, D2 identity checks and lazy expiry are documented in
  docs/report-import.md. Existing findings start at revision zero.
- From backend, .venv/bin/python -m scripts.verify_test --b2 passed 14 guards
  and 4 migration cases (3.10s for migration cases). PostgreSQL rejected
  unaudited status updates and history updates/deletes. The --o7 run initially
  failed one access test with a reused JSONL header. Corrected the status
  request to send JSON. Rerun passed 14 guards, 2 readiness/health and 474
  offline tests (127.79s offline, 6 warnings, zero skips). 498 collected
  includes 6 aliases and 2 excluded host tests (firewall and real job bridge).
  Guard counts overlap. Disposable teardown passed.
- test_reviewed_finding_history verified concurrent 200/409, failed audit
  rollback, partial and mismatched batch rejection, fixed, regression,
  acceptance and expiry with concurrent reads. Four revisions matched four
  audit entries and chain verification passed. The project access test
  verified foreign 403/404 and member read-only access.
- Ruff, mypy (126 files), git diff --check, frontend npm run typecheck,
  npm run lint, Prettier and npm test (47 passed in 11 files, zero skips)
  passed. Root bash scripts/verify-release.sh passed the offline production
  build and local Chromium 159.0.8154.6 check. A reviewed source revision
  and its event survived restart, replay and evidence deletion. Teardown
  passed. Review is available through the API and typed frontend service.
  No new review screen, live assessment or privileged host test.

### 2026-12-24 · D5 · Project findings screen and read-only CLI · PASS

- Working tree based on 4b495bd. ImportedFindings uses authorized projects,
  explicit preview and import, grouped sources, escaped evidence and review
  history. The demo pages and real dashboard metrics remain separate.
  findingsService.importedProject reads metadata in pages of 100 before
  filtering and displaying 10 per page. This trades memory and load time for
  complete counts, with an explicit failure at the 1,000-page safety bound.
- Frontend npm run typecheck, npm run lint and npm test passed (48 tests,
  11 files, zero skips), including a 101-record boundary and partial preview.
  CLI Ruff and pytest passed (20 tests, zero skips). The CLI uses an existing
  session via hidden prompt or stdin and only GETs loopback project resources.
- Initial browser run stopped on the exact Status selector. Added explicit
  filter labels. Root bash scripts/verify-release.sh then passed the locked
  production build, disposable CLI install and Chromium 159.0.8154.6 check
  against the migrated local API. Synthetic release fixture showed malformed
  preview feedback and an unsaved warning, then two related Gitleaks records
  in one group. The fixed filter returned 1 of 2. Both source links, escaped
  redacted detail and open to fixed history survived the tested navigation.
  History persisted on reload and restart. CLI list returned two and show
  matched the reviewed observation. Browser external request count was zero.
  Both real findings KPIs stayed unavailable. No target or scanner was used.
  Disposable teardown and git diff --check passed.

### 2026-12-24 · A1 · User-owned provider credentials · PASS

- Working tree based on 4b495bd. Migration a1b7e643fc02 extends
  AiProviderConfig with per-user ownership. Legacy singleton records are
  disabled and unassigned. Head-only GET/PUT/PATCH/DELETE at /api/v1/ai/config
  use existing sessions and CSRF. AES-GCM binds owner and provider to the
  envelope. Separate protected key file, fixed mask, no-store responses,
  local revoke and recovery limitations documented in docs/ai-credentials.md.
- Backend .venv/bin/python -m scripts.verify_test --b2 passed 14 guards
  and 4 migration checks (3.74s). --o7 passed 14 guards, 2 readiness/health,
  475 offline (187.27s, 6 warnings, zero skips). 499 collected including
  6 aliases and 2 host exclusions (firewall and container/bridge).
  Guards overlap. Ruff and mypy (128 files) passed. test_private_ai_settings
  exercised developer denial, two heads, CSRF, wrong scope, replacement,
  missing/wrong/unsafe keys, revocation, deletion, logs and storage canaries.
- Frontend npm run typecheck, npm run lint, Prettier and npm test passed
  (49 tests, 12 files, zero skips). ai.service.test.ts covered cache and
  error projection. Root bash scripts/verify-release.sh passed twice
  with production build and Chromium 159.0.8154.6. Verified masked UI,
  browser storage, logs, recreated API with missing then restored key and
  deletion. Final run checked in-memory pg_dump data for the encrypted row
  and absence of generated provider and installation key canaries. Both
  disposable teardowns and git diff --check passed. No provider call.
  Installation key provisioning and provider-side revocation remain manual.

### 2026-12-24 · A2 · AI provider adapters · PASS

- Working tree based on 4b495bd. Checked all four official SDK examples and
  HTTP references linked in docs/ai-credentials.md. Used locked HTTPX for
  Adapter.generate, configured, Gemini, Groq, OpenRouter and local Ollama.
  Empty model defaults, fixed destinations, one attempt, no redirects,
  no alternate providers, bounded time and bytes. Head-only CSRF-protected
  POST /api/v1/ai/config/test sends a fixed probe only on explicit request.
  Settings separates configured models from responses. No analysis wired.
- Generated test configuration and pytest tests/unit/test_ai_providers.py
  passed 53 cases with mock transports. The backend --o7 gate includes
  those tests. 552 collected, six aliases and two host exclusions (firewall
  and real container/bridge). 14 guards, two readiness/health and 528 offline
  tests passed (167.07s offline, six warnings, zero skips). Ruff and mypy
  passed (130 files). No CI provider key or live inference required.
- Frontend npm run typecheck, npm run lint, Prettier and npm test passed
  (50 tests, 12 files, zero skips). bash scripts/verify-release.sh passed
  the production build and Chromium 159.0.8154.6 with AI disabled, including
  imports, CLI, WebSocket delivery and restart. Both disposable teardowns
  and git diff --check passed. Live availability, account quotas and the
  configuration of a separately managed Ollama daemon remain unverified.

### 2026-12-24 · A3 · Consent and input controls · PASS

- Working tree based on 4b495bd. ai_consent.prepare and summary use the
  current explicit D4 review of this exact source and the D3 AI projection.
  The head sees impact-v1 instructions, JSON, model and provider. Redis
  consumes a session-bound ticket once within 120 seconds. Provider and
  credential changes invalidate it. The settings probe also needs explicit
  permission. No retrieval, tools, raw evidence or real inference in tests.
- Initial O7 run had one failing consent fixture (532 passed). D3 rejects
  the secret-shaped path. Asserted that rejection, then tested an admissible
  path with an instruction-like rule and an untrusted canary message.
  Focused test passed and scripts.verify_test.verify(o7=True) reran with
  14 guards, 2 readiness/health and 533 offline tests passed (130.31s
  offline, 6 warnings, zero skips). 557 collected including 6 aliases and
  2 excluded host checks for firewall changes and real container/bridge.
  57 focused provider tests overlap. Mock transport saw zero sends for
  refusal and changed provider, one for concurrent approvals (200/409).
  Backend Ruff and mypy passed (131 files).
- Frontend npm run typecheck, npm run lint, Prettier and npm test passed
  (50 tests in 12 files, zero skips). bash scripts/verify-release.sh
  passed the production build, Chromium 159.0.8154.6 exact preview and
  refusal (403), restart and teardown. All disposable stacks removed.
  git diff --check passed. Guidance is unverified text. No local reference
  retrieval implemented. Live model behavior remains unverified.

### 2026-12-24 · A4 · Validate AI recommendations · PASS

- Working tree based on 4b495bd. Migration a4c651e923bd follows a1b7e643fc02.
  Guidance and validate_output use a closed impact-v2 vocabulary for
  synthetic observations with unknown coverage. Owner-scoped advice records
  include the reviewed revision, provider, model, input digest, prompt
  version, review state and rejection timestamp. No raw reply is retained.
- Backend --b2 passed 14 guards and 4 migration cases in 3.66s for cases.
  Focused mock adapter and schema tests passed 70. test_analysis_consent
  passed individually and in scripts.verify_test.verify(o7=True). Gate
  collected 570 including 6 aliases and 2 host exclusions (firewall and
  container/bridge). Passed 14 guards, 2 readiness/health and 546 offline
  tests (178.19s offline, 6 warnings, zero skips). Counts overlap. Ruff
  and mypy passed (135 files). Checked invented references, markup, invalid
  certainty, malformed/oversized/refused output, deletion during inference,
  duplicate tickets, reuse, repeated rejection and unchanged permissions,
  finding detail and history.
- Frontend typecheck, Prettier, lint and Vitest passed (51 tests in 12
  files, no skips). Initial lint reported a parse error during release
  fixture editing. node --check and lint passed on the completed file.
  bash scripts/verify-release.sh passed locked production build and
  Chromium 159.0.8154.6 seeded rejection, reload and unchanged history.
  git diff --check and disposable teardowns passed. No live AI calls.
- Independent simultaneous consents may each use quota before the first
  result is stored. Only one record per identity can persist. Older rows
  are withheld when the source is stale. See docs/ai-credentials.md.

### 2026-12-24 · A5 · AI settings and finding guidance — PASS

- Working tree based on 4b495bd. AiSettingsPage and AnalysisConsent use the
  validated API, write-only credential entry, masked state, diagnostics,
  exact safe preview and one-send consent. Added generation and review
  dates, uncertainty and local source links. Migration a5c03ec25ba1 adds
  approval history. The owning head can approve or withdraw advice.
  Project developers read only approved, current advice. See docs/ai-credentials.md.
- Disposable backend verify_test --b2 passed four migration checks.
  --o7 passed 14 guards, 2 health checks and 546 offline tests (6 warnings,
  160.49 s for offline tests). Six aliases excluded from discovery totals
  for execution. Two host checks excluded, real firewall and worker bridge.
  Ruff and mypy passed. Frontend typecheck, ESLint, Prettier and Vitest
  passed (12 files, 51 tests, 0 skipped).
- bash scripts/verify-release.sh passed the production build and Chromium
  159.0.8154.6 with generated accounts and a loopback mock. Verified
  disconnection, diagnostic success, refusal, quota failure, retry, approval,
  developer denials and read access, withdrawal on reload, and stale evidence
  (409). Disabled or unconfigured AI allowed findings, dashboard, CLI,
  WebSocket delivery, restart and logout. Mask and credential canary checks
  passed. No live inference or host isolation test. Disposable teardown passed.

### 2026-12-24 · R1 · Trusted report templates — PASS

- Working tree based on 4b495bd. report_snapshot.snapshot freezes Report metadata,
  authorized project batches and unpaginated issue pairs into immutable v1 values.
  Uses evidence.state and correlation.correlate. The caller supplies complete
  authorized inputs. No report endpoint, job, persistence change or migration.
  Fixed headings replace free text. Only known fixture labels and component
  names, typed statuses, opaque references and aggregate diagnostics survive.
- report_templates.render provides executive severity counts (disagreements
  counted once as mixed) and technical provenance. All members require a
  reviewed fix to close a group. Accepted risks remain outstanding. No AI
  suggestions included. Coverage always unavailable for these synthetic imports.
- From backend, .venv/bin/python -m scripts.report_examples generated
  docs/report-examples/{empty,incomplete,mixed}.json and preview.html.
  Group / outstanding / reviewed fixed counts were 0/0/0, 1/1/0 and 2/1/1.
  Mixed has three observations. Incomplete and mixed include a rejected row.
- From backend, .venv/bin/python -m scripts.verify_test --r1 passed 14 guards
  and 27 tests (4 warnings, no skips), migration, identity and teardown.
  Four stored findings matched all three API groups in the disposable fixture.
  Ruff, mypy (139 files), preview ESLint and git diff --check passed after
  correcting a line length and Counter annotation.
- From frontend, node tests/report-preview.mjs passed in offline Chromium
  159.0.8154.6 after the restricted launch was denied. Checked landmarks,
  heading structure, a 300-character title at 320px and print width, tagged
  A4 PDF generation (34,540 bytes in memory), zero browser requests.
  No physical printer or screen-reader test.

### 2026-12-24 · R2 · Generate and protect exports — PASS

- Working tree based on 4b495bd. Extended Report via b21ad946af12.
  projects.request_export, export_status and download_export reuse project
  access. report_jobs.enqueue freezes R1 inputs once and sends IDs to Celery.
  attempt tokens fence stale deliveries. report_exports.generate renders HTML,
  PDF (fpdf2 2.9.0, text only), JSON and SARIF review results from that snapshot.
  See docs/report-exports.md for the API, limits, retry and retention policy.
- From backend, .venv/bin/python -m scripts.verify_test --b2 passed 14 guards
  and 4 migration checks. --r2 passed the same 14 guards and 10 tests
  (3 warnings, 0 skipped, 9.02 s). Included real disposable Redis/Celery
  delivery with PostgreSQL, failed render and retry, dispatch failure,
  duplicate and stale delivery, outsider denial, expiry and purge.
  Disposable teardowns passed. Separate offline export, correlation and
  evidence selection passed 22 tests, overlapping R2. JSON and SARIF parsed
  and compared by group and record. File and network guards stayed silent.
- .venv/bin/python -m scripts.check_report_pdf passed Poppler extraction and
  raster margins on 16 pages with 96 group IDs and references, no canary.
  Visually inspected pages 1, 9 and 16. Ruff and mypy (143 files) passed.
  A redundant uv sync timed out waiting for the first download's lock.
  Original sync completed, offline lock and inexact sync checks passed.
  git diff --check passed. No live targets, inference or privileged services.
- New requests require a client UUID. Expired links are blocked at 24 hours.
  Beat and a worker are needed to remove stored files. Already downloaded
  copies and backups remain outside application retention. No UI changes.

### 2026-12-24 · R3 · Remediation assignments — PASS

- Working tree based on 4b495bd. Migration c32bb1a980dc extends
  RemediationTask. Existing revision-zero rows are retained outside the
  current workflow. One versioned assignment per imported finding. Project
  owners and heads assign and review. Only active explicit members can own
  tasks. Membership removal invalidates the assignment even after rejoining.
  Changing assignment resets progress. Due dates use UTC calendar days.
- projects.py uses /projects/{project_id}/remediation-members and
  /remediation-tasks, plus /findings/{finding_id}/assign, /remediation and
  /remediation/review under the same project. remediation.change serializes
  writes and commits AuditService.record with each change. Audit metadata
  excludes rationale. Progress 100 awaits independent review. Approval does
  not close findings. No notification transport. RemediationPanel uses
  findingsService.assign, listRemediationTasks and updateRemediation.
- From backend, .venv/bin/python -m scripts.verify_test --b2 passed four
  migration checks. --r3 passed 14 guards and 9 tests (3 warnings, no skips).
  First run selected inventory by array position. Changed the test to select
  exactly one issue by kind. Concurrent reassignment returned 200 and 409.
  Six committed revisions matched six actors/events in a valid chain.
  Verified overdue status, invalid and removed owners, rejoining, logout
  and sign-in persistence, and unchanged finding status and history.
  Ruff and mypy (143 files) passed.
- From frontend, npm run typecheck, lint, npm test (52 passed in 12 files,
  no skips) and npm run build passed. Vite warned about the 692.01 kB main
  bundle. Prettier and git diff --check passed.
- bash scripts/verify-release.sh first exited before task checks. Cleaned
  its isolated resources and paired response waits with clicks. Second run
  built images but failed during startup, cause unconfirmed. Host reported
  346 MB free. Reran frontend/tests/release.mjs --cached with those images
  in a new disposable Compose project using --no-build. Chromium 159.0.8154.6
  passed assignment, overdue display, developer submission and logout,
  independent approval with finding still open, restart checks and teardown.
  Removed the four R3-generated image tags. No shared cache pruning.

### 2026-12-24 · R4 · Compare saved evidence — PASS

- Working tree based on 4b495bd. GET /api/v1/projects/{project_id}/retest
  takes baseline and followup batch UUIDs. projects.compare_imports uses
  get_readable_project. retest.compare_batches binds both reads to the
  project, applies retention and reuses observation_identity. No job, queue,
  notification or status write occurs during comparison.
- Scope is the synthetic dependency inventory, not a hostname. The same
  tool (Trivy or Dependency-Check) and dependency-json/1.0 parser, ecosystem,
  package and exact version are required. Time is server import order, not
  a claim about when the source tool ran. Assessment coverage remains
  unavailable. Unknown identity, conflicting reviews and incompatible
  sources remain unverified. Positive matches can survive partial input.
  Omission needs matching inventory scope and two intact parsed batches
  to become a candidate. Even then it is only a prompt to review.
- The latest reviewed fix before follow-up distinguishes recurrence from
  persistence. Later decisions leave comparison output stable. Expiry and
  deletion intentionally override replay. BatchComparison uses the existing
  D4 owner/head review endpoint with explicit verification and revision.
- From backend, .venv/bin/python -m scripts.verify_test --r4 passed 14 guards
  and 33 tests (0 skips), migration, connection checks and teardown. Synthetic
  partial fixture had one new, one persistent, one regressed, zero candidate
  resolved and one unverified. Complete fixture changed only the omission to
  candidate resolved. Verified exact reasons, byte-stable replay, 403/404,
  invalid order, no automatic closure and zero ScanJob rows. Ruff and mypy
  passed (145 files). Used SQLAlchemy 2.1 distinct_on for historical reviews.
- Frontend typecheck and Vitest passed (53 tests in 12 files, no skips).
  Non-demo production build passed with a 691.86 kB main chunk warning.
  From frontend, node tests/retest.mjs passed offline Chromium 159.0.8154.6
  with mocked responses after correcting the test URL accessor and including
  the required nullable transition expiry. Partial omission had no fix
  control. Unchecked form caused no write. Explicit confirmation sent one
  status PATCH, with no unexpected requests. API and browser tested separately.

### 2026-12-24 · R5 · Private report and retest workflow — PASS

- Working tree based on 4b495bd. projects.list_exports and report_summary
  share current project authorization with status, generation and download.
  ProjectReports uses real status polling, original request keys on retry
  and accessible download links from the configured API client. Project
  links connect BatchComparison, ImportedFindings, remediation tasks and
  ImportMetrics. Synthetic totals and coverage warnings stay separate
  from security KPIs. No project is silently selected in the live view.
- CLI reports list/export reuse the hidden session input and local API.
  Output uses exclusive 0600 creation. See cli/README.md and docs/report-exports.md.
  Release Compose enables one local report-only Celery worker with expiry.
  Registry inspection initially found eager task imports via workers/__init__.
  Fixed that import and added a fresh-process test. Final registry had only
  generation and expiry, remote control off, no scan task or startup hook.
  Generated-settings Compose inspection confirmed three nonprivileged
  services and one loopback binding. No release stack deployed.
- Backend .venv/bin/python -m scripts.verify_test --r5 passed 14 guards,
  migrations and identity checks, production build, Chromium (1 passed,
  0 skipped), and 6 tests (2 warnings). Real loopback API with test data,
  PostgreSQL, Redis, Celery and compiled non-demo UI via Vite preview.
  scripts/b6/reports.ts exercised imports, assignment, developer submission,
  comparison, a deliberately lost acknowledgement and idempotent retry.
  AI config was empty. CLI and UI agreed on one report and byte-identical
  PDF and JSON files. Another project's ready artifact returned 403,
  wrong-project lookups returned 404, CLI exited 3 with no file.
  Dashboard matched 2 batches, 1 ready report, 1 awaiting review, 1 overdue.
- --r2 regression passed 11 tests (3 warnings, overlapping R5) with the
  standard worker. Disposable teardowns passed. CLI pytest 26 passed.
  Frontend Vitest 57 passed in 13 files. No skipped tests. Typecheck,
  lint, changed frontend file formatting, Ruff, mypy (146 files) and
  git diff --check passed. Full release image rebuild was not exercised.

### 2026-12-24 · P1 · Release boundary · PASS for offline application checks

- Reviewed 4b495bd plus existing uncommitted work against O5 and O8.5.
  The release published only loopback, but the API still admitted operations
  that could request DNS or provider access. The API imported scan tasks
  and ran reconciliation. Data services lacked explicit capability drops.
- compose.release.yaml now drops ALL capabilities and sets no-new-privileges
  on all three non-root services. PostgreSQL and Redis use the internal
  data network. Only the backend publishes 127.0.0.1 (default 8765).
  Dockerfile.release defaults to production with empty management endpoints.
  The local Docker client is used for management only.
- Settings.local_only, require_job_runtime and require_provider_runtime guard
  the release. Scan task registration, startup reconciliation, scope validation
  and approval, launches, cancellation, provider setup and sends are disabled.
  The release consumes only report jobs and expiry. The separate cached
  browser fixture explicitly opts into a loopback AI mock. No cloud model
  is available under release policy. AppShell and release doctor check
  GET /api/v1/capabilities. The existing CLI development mode is separate.
- From cli, .venv/bin/python -m pytest -q passed 41 tests including real
  Compose rendering with generated settings, unsafe manifest mutations,
  policy mismatch and no probe for a stopped API. From backend,
  .venv/bin/python -m scripts.verify_test --r5 passed 14 guards, migration,
  authenticated connections, production UI build, API readiness, 1 Chromium
  test and 7 reporting tests (2 warnings). No skipped tests. The head session
  saw the policy banner and six policy-specific 403s. Head and developer
  retained local import, review, comparison and private PDF/JSON workflows.
  The production import test blocked DNS, socket connects, Docker client
  creation and subprocesses. Disposable project teardown passed.
- Separate cached postgres:16 and redis:7-alpine checks used disposable
  tmpfs, no network, non-root users, cap-drop ALL and no-new-privileges.
  Both reached readiness with PID 1 CapEff zero and NoNewPrivs 1 and were
  stopped with auto-removal. No release volumes or environment files used.
- Frontend npm run typecheck, npm run lint and npm test passed (57 tests,
  13 files). Prettier with frontend config, CLI and backend Ruff, backend
  mypy (146 files) and git diff --check passed.
- UNVERIFIED on the installed host: rebuilt release image and full Compose
  startup together, actual host port reachability, namespace and volume
  isolation, kernel security profiles, firewall and egress enforcement.
  The backend's ordinary bridge is not a deny-all egress policy. No network
  testing, privileged sidecars, live AI or firewall changes were used.

### 2026-12-25 · P2 · Release audit integrity · PASS on disposable storage

- Reviewed 4b495bd plus local work. O8.7 already supplied serialized appends
  and a current-head-only GET /api/v1/audit-logs/verify. Kept its schema and
  historical hash inputs. Added a static X-Audit-Action on discontinuity.
  Anonymous and developer checks returned 401 and 403. Verification ran in
  read-only transactions and left the synthetic incident unchanged.
- The old API login owned the schema. Dockerfile.release now renders Alembic
  SQL offline for fresh database initialization under non-login aegis_owner.
  backend/grants.sql.inc gives the shared API and report worker login SELECT
  and INSERT on audit_logs. No account deletion or ID updates can cascade
  into historical rows. app.release_policy.verify_storage refuses owner
  credentials and stale schemas before the API starts. No revision was edited.
- Retained report.imported. Added credential lifecycle, consent decisions,
  report attempts, failures, readiness, downloads, expiry and owner-side role
  maintenance events through AuditService. No credential, ticket, report body
  or provider output in new details. Role changes and event insertion roll
  back together. Owner maintenance is outside the API image.
- From backend, .venv/bin/python -m scripts.verify_audit_release passed on
  PostgreSQL 16.3 and 18.6 with private Unix sockets and TCP disabled. A
  sequence privilege regression failed first and passed after granting USAGE
  on the single configuration ID sequence. Verified one event after restart,
  two after pg_dump/pg_restore and three after a new append. Checked seven
  permission denials on each database. A deliberate owner alteration on the
  restored copy flagged position 1 without exposing the canary. Original
  chain stayed valid. Release browser seed SQL passed separately as owner.
- From backend, .venv/bin/python -m scripts.verify_test --p2 passed 14 guards
  and 9 focused tests (2 warnings). --r5 repeated the guards, production UI
  build, readiness, Chromium (1 passed) and reporting (7 passed, 2 warnings,
  overlapping coverage). Both teardowns passed. CLI pytest 41 passed.
  No skipped tests. Backend Ruff and mypy (148 files), frontend lint, Node
  syntax, release shell syntax and git diff --check passed.
- See docs/audit-retention.md for retention, backup, incident handling and
  owner cutover. Existing databases require separate owner-managed upgrades.
  Full image rebuild and migration of an installed volume remain UNVERIFIED.
  The chain alone cannot detect a privileged coherent rewrite or tail removal.
  No live AI, target testing, privileged containers or existing volumes used.

### 2026-12-25 · P3 · Backup, restore and local diagnostics · PASS on disposable data

- Reviewed 4b495bd with prior work retained. Added aegis backup and restore
  with --dry-run and optional --keep. The release producer checks the current
  head session and captures a repeatable-read snapshot. Version 1 uses
  authenticated encryption, a separate key, bounded data and SHA-256 per
  table. No archive SQL or filesystem paths are executed. The P2 PostgreSQL
  setup now also supplies private TCP-disabled restore destinations.
- From backend with PostgreSQL 16 tools first in PATH, .venv/bin/python -m
  scripts.verify_backup passed using generated records and the installed CLI.
  Compose dispatch was replaced by local execution of the same backend module.
  The dry run took 1.475 s. Restore took 2.191 s internally and 3.689 s wall
  time including CLI startup. The disposable archive SHA-256 was
  e9acb88f525bbe6cf90d1255ae76d16b72d3c60cf897c332807c4a896331a6ec.
  All 17 table checksums matched for 12 records. Two users, three report
  references and one each of project, profile, batch, finding, observation,
  audit event and pending cleanup survived. One evidence link and the audit
  chain verified. Sessions and artifact canary stayed out. Developer export
  failed. A separate --keep check verified a private stopped cluster with
  TCP disabled and removed only the generated test copy.
- GET /api/v1/admin/readiness returned 401/403 without head access. The
  fixture reported at least 240 seconds queued, one pending cleanup, one
  failed report and simulated low space. An injected outage returned safe
  503. P2 restart, ownership and incident regressions passed.
- CLI pytest 50 passed. Backend tests/unit/test_backup.py 8 passed with
  generated guarded settings. No skips. Covered bad keys, corruption, future
  version, wrong revision, checksum and count mismatch, unsafe paths,
  overwrite, failed capture and low space. CLI and backend Ruff and backend
  mypy (150 files) passed. No release volumes or environment files changed.
- See docs/backup-recovery.md. Limit 16 MiB. Raw evidence, provider credentials,
  sessions and report payloads are excluded. API temporary storage and queued
  report age are local indicators. PostgreSQL volume free space, live release
  Docker transport, broker latency and production cutover remain UNVERIFIED.

### 2026-12-25 · P4 · Secrets and request limits · PASS with disposable release

- Reviewed 4b495bd and existing working changes. Before edits B3 passed 23
  tests after 14 guards. Eight of eleven new secret, proxy and log checks
  failed. Baseline non-demo assets already excluded sample identities.
- Production Settings now rejects missing, malformed or shared signing and
  service keys and unauthenticated storage URLs. Production ignores developer
  dotenv files. Release CLI checks file ownership, link count and modes
  0400/0600 and five independent generated secrets after Compose interpolation.
  Root and backend example credential fields were verified blank. Observed
  private files were mode 0600. No real settings or credentials changed.
- Removed the process-local login limiter fallback. Bound Redis waits and
  return 503 during outages. Preserve five failures per IP and account per
  15 minutes. Walk forwarded addresses from the trusted peer and disable
  implicit Uvicorn forwarding. Sign-in JSON is bounded to 8192 bytes.
  Existing streamed report limits remain 65536 bytes. Authentication errors,
  query logs and database parameter diagnostics are sanitized.
- From backend, .venv/bin/python -m scripts.verify_test --p4 passed 14 guards,
  45 focused tests, one real disposable Redis outage test and one repeated
  login after Redis recovery. Verified 429 throttling, CSRF and session
  revocation, malformed hashes, oversized streams and synthetic key rotation.
  Signing key replacement invalidates CSRF bindings. Existing read sessions
  need explicit revocation. See docs/rotation.md for protected recovery.
- From cli, .venv/bin/python -m pytest -q passed 54 tests. No skips. Backend
  and CLI Ruff, backend mypy (151 files), release fixture ESLint and Prettier,
  shell syntax and git diff --check passed.
- From backend, .venv/bin/python -m scripts.verify_packages built and inspected
  CLI and backend wheels (11706 and 1774 bytes) and 47 non-demo frontend
  assets (1759702 bytes). No tested canaries or sample logins found.
- Offline npm ci reported ENOTCACHED. From the root, bash scripts/verify-release.sh
  --installed used a disposable copy of 601 installed packages with matching
  lock metadata and no missing required entries. One Chromium 159.0.8154.6
  journey passed against the compiled release and local-only provider stub.
  Fresh database had zero accounts before fixture insertion. Verified secure
  cookies, CSRF denial, masked diagnostics, restart, key recovery, logout and
  disposable teardown. No live AI or target traffic. A clean npm cache-only
  reinstall and rotation of an installed system remain unverified.

## 2026-12-25 · P5 · Repeatable CI

Base 4b495bd with existing working-tree changes. Ran the jobs individually
from repository root with `bash scripts/ci.sh <job> --cached`. Each ran in
a fresh source copy including non-ignored local additions. No commits,
publishing, live orchestration, host firewall changes or provider calls.

- .github/workflows/ci.yml declares eight required jobs plus acceptance.
  Pinned uv and uv_build 0.13.13, Python 3.14.10 and Node 24.22.2. Local npm
  12.2.0. Read-only checkout with credential persistence disabled. Jobs use
  an allowlisted environment. Guarded service jobs generate private test
  settings and tmpfs projects on loopback 55432 and 56379. Added bounded
  exclusive-bind checks after a previous run left 55432 unavailable.
- Backend Ruff and mypy passed (151 files). O7 discovery counted 615 nodes.
  Unit 14 guards and 555 others passed. Integration 2 readiness/health and
  36 top-level tests passed (32 honesty, 4 WebSocket, 9 warnings). Total
  607 distinct offline passes. Six aliases covered by unit cases. Excluded
  two host-only tests for real egress and supervisor resources. No pytest
  skips. Repeated configuration guards excluded from distinct counts.
- Migrations 4 passed. Reports 12 passed with 3 warnings, 16 PDF pages,
  96 groups and references, margins and canary checks passed. These focused
  runs are separate from discovery counts and can overlap unit tests.
- CLI Ruff and 54 tests passed. Installed the wheel with locked dependencies
  in a second virtualenv. Help and version (0.2.0) succeeded. Doctor and
  JSON status returned expected unconfigured exit 2 without invoking Docker.
  Package checks passed on CLI and backend wheels (11706 and 1774 bytes)
  and 47 release assets (1759702 bytes).
- Frontend typecheck, lint and builds passed with Vite chunk size warnings.
  Vitest 57 passed in 13 files. Playwright listed demo 4 plus 1 narrow
  review fixture, ws-delivery 2, integration 1, separate mock-api 23.
  Ran demo 5, ws-delivery 2 and mock-api 23 with zero skips. Live orchestration
  discovery only. Updated outdated project selectors, routes and failure
  expectations in scripts/f1/live-data.spec.ts. An initial confirmation
  timeout and one intermittent session outage failure did not recur on
  the complete rerun. The outage case also passed 3 isolated repetitions.
- Negative control omitted test_ws_delivery.py in a disposable copy.
  `--o7 --preflight` exited 1 before services with "Required offline suite
  missing". Node regression 1 passed for missing/empty browser projects.
  Local YAML and acceptance shell checks rejected missing, failed and skipped
  job results. Shell syntax and git diff --check passed.
- Offline npm ci returned ENOTCACHED. Local runs copied 601 installed entries
  after checking lock metadata, without independently hashing package files.
  Hosted Actions, fresh npm ci and branch protection remain unverified.
- B6 initially failed after restart on the retired global findings UI
  expectation. Replayed only the B6 half of integration in a fresh copy
  after updating scripts/b6/application.spec.ts. One Chromium journey passed,
  zero skipped. Real scoped 200 and unrelated developer 403, simulated scoped
  404 and retry to the real empty list, configuration after restart, audit
  and both logout redirects passed. Disposable service teardown passed.
  Local P5 passed across the individual runs. No hosted run claimed.

## 2026-12-25 · P6 · Local defensive review

Local PASS on base 4b495bd with pre-existing edits. See docs/P6_REVIEW.md
and docs/P6_RISKS.csv for scope, trust assumptions, lock inventory, evidence
and independent review. No distribution or external probing.

- CLI release checks initially passed 19 existing cases but failed all five
  new synthetic destination and build drift cases. validate_release now checks
  service credentials against full resolved URLs, selected loopback origin,
  local build inputs and Redis tag. Updated the generated changed-port fixture.
  From cli, .venv/bin/python -m pytest -q --tb=no passed 59. Ruff passed.
- Audit list privacy regression initially failed (9 other P2 tests passed).
  Added audit-logs to evidence_path for existing no-store, generic validation
  and logging controls. From backend, .venv/bin/python -m scripts.verify_test
  --p2 passed 14 guards and 10 focused cases with 2 warnings. Disposable
  PostgreSQL and Redis readiness, migration, identity and teardown passed.
- With generated test settings from tests.config_guard and scripts.verify_test.run,
  pytest test_import_contract, test_report_import and test_evidence passed 182.
  test_ai_providers and test_ai_recommendations passed 70 using mock transports.
  test_report_exports, test_report_templates and test_release_secrets passed 22
  including the new risk gate test. scripts.check_report_pdf passed. From frontend,
  Vitest ai.service.test.ts and reports.service.test.ts passed 7 across 2 files.
  No skips in the executed suites. Backend Ruff and mypy passed (151 files).
- The first private PostgreSQL start failed in the restricted environment.
  From backend with PostgreSQL 16 tools on PATH, .venv/bin/python -m
  scripts.verify_audit_release passed with private socket access. Restart,
  restore, seven runtime denials on each database and first discontinuity
  detection on a deliberately changed copy passed. Original stayed valid.
- From root, bash scripts/ci.sh packages --cached passed the register check
  and synthetic canary inspection on CLI and backend wheels (11978 and
  1774 bytes) and 47 UI assets (1759702 bytes). Copied 601 installed npm
  entries with matching lock metadata. Negative tests rejected open high
  and critical entries and a missing baseline. git diff --check passed.
- --o7 --preflight discovered 617 backend tests. No full-suite claim.
  Host firewall and supervisor checks excluded. No live providers, real scans,
  hosted CI or external advisory checks. Two medium risks open for dependency
  and image review. No unresolved high or critical finding in local scope.

## 2026-12-25 · P7 · Operator guide

Base 4b495bd plus existing workspace changes. README.md now points to
docs/operator-guide.md for the installed release, cli/README.md for the
0.2.0 source CLI, docs/dev-setup.md for development, docs/api-auth.md for
session behavior and CONTRIBUTING.md for verification. Earlier frontend-only
descriptions, CLI versions and old test counts remain historical evidence.
The installed release has no default account, first-user CLI, live testing
or external provider workflow. Refresh distribution examples after L6.

- Root `bash scripts/verify-operator.sh` passed in a clean temporary copy
  without importing user settings. Locked CLI and backend sync used local
  caches. Help for all nine commands and four findings/report subcommands,
  version, headless dashboard paths on 5173, 8765 and 9876, 42 links and
  required example filenames checked. Generated new private settings in
  the copy only. Real Compose rendering with an empty simulated service
  list gave doctor exit 0 with runtime unverified and JSON status exit 5
  with not_checked. CLI pytest 59 passed including fake management calls.
- From backend/ in that copy, scripts.verify_test preflights passed
  14 guards per run, 6 mocked B1 checks and O7 discovery of 617 nodes.
  S8 passed 167 offline tests. The sample preview passed Chromium
  159.0.8154.6 at 320 px and print, tagged PDF 34540 bytes, zero requests.
  A separate clean frontend/ with copied dependencies ran the documented
  strict-port Vite command. The local HTML shell returned 200 on /dashboard
  and /login. Only that test process was stopped.
- Checked reports list with a synthetic complete response and mock transport.
  The first incomplete fixture returned exit 4. From a fresh backend/ copy,
  scripts.verify_backup used a private PostgreSQL 16 socket and fake Docker
  transport. Head backup, developer denial, dry run, disposable restore
  (4.427 s wall time, 12 records, 17 table checksums, one evidence link)
  and corrupt/incompatible rejection passed. No live cutover.
- Root `bash scripts/ci.sh all --cached` lost its first terminal session.
  The complete rerun exited 0 across all eight jobs. Frontend typecheck,
  lint, builds and 57 Vitest tests in 13 files passed. Playwright passed
  23 mock API, 5 demo, 2 socket and 1 B6 restart case. Backend Ruff and
  mypy (151 files) passed. Of 617 collected, 609 distinct offline passes
  comprised 14 guards, 557 other units, 2 readiness/health and 36 top-level
  cases (9 warnings). Six aliases counted once. Host firewall and real
  supervisor cases excluded. Live orchestration discovery only. No skips
  in executed suites. CLI 59 and installed wheel smoke passed, migrations
  4 passed, reports 12 passed (3 warnings), 16 PDF pages and 96 groups
  verified. Package policy, two wheels and 47 assets passed. Disposable
  teardown passed. Focused runs overlap, counts are not additive.
- P7 local PASS. No installed start, stop, persistent development Compose
  startup, account seeding, hosted CI or final L6 install was performed.
  Management changes covered by fakes. Cached frontend metadata matched
  601 installed dependencies. Cold installation remains unverified.

### L3 — Private first run · 2026-12-25

- Local acceptance PASS on working tree based on 4b495bd. The original
  CLI returned exit 2 for init help. Added preflight, init, managed release
  selection, owner-side first-head transaction, tests and recovery guidance.
- Clean disposable CLI job (bash scripts/ci.sh cli --cached) passed on
  Python 3.14.10. Ruff passed, 72 tests passed including 13 first-run cases,
  zero skips. Built and installed aegis-management 0.2.0 wheel and checked
  both new help entries. Offline operator guide verification exited 0.
- Real Compose rendering with fake daemon operations and synthetic terminal
  input covered headless first run, custom port, bind refusal, dependency
  outage, low space, permission errors, legacy settings, interrupted prompt
  and unknown commit, lost settings and volume, recovery and repeat init.
  Same project and settings bytes, one write. Separate ephemeral loopback
  bind and private helper pipe checks passed.
- From backend, .venv/bin/python -m scripts.verify_first_head passed with
  PostgreSQL 16 on a private disposable Unix socket. One active head,
  verified password, unchanged identity and hash after two retries and
  one valid audit event. Ruff and mypy passed on both new backend scripts.
- Actual Docker builds, daemon storage, physical terminal input and live
  installation remain unverified. The disk threshold checks the settings
  filesystem only. No existing credentials, environment files or volumes
  changed. Keep matching installation metadata, secrets and volumes together
  during recovery. No automatic migration from legacy checkout settings.

### L4 — CLI and runtime packaging · 2026-12-25

- Working tree based on 4b495bd. Added scripts/package.py targets wheel,
  deb, rpm and all. Extended backend/scripts/verify_packages.py. Added
  scripts/verify-native.sh, scripts/verify-deb.sh and docs/packaging.md.
- Initial rebuilds differed in twenty dependency RECORD files containing
  hashes of temporary entry points. Excluded entries for unshipped wrappers
  and sorted remaining records. Two fresh amd64 builds with --desktop then
  matched byte for byte. P6 policy and 47 compiled assets (1,759,702 bytes)
  passed. Python 3.14.10, uv 0.13.13, Node 24.22.2, RPM 6.1.0 and
  dpkg-deb 1.23.11. Extracted RPM tools used without host installation.
- SHA-256 and byte counts for local unsigned outputs in dist/l4-0.2.0
  - Wheel 0.2.0, 17,039 bytes, 9b077eb317e8d70b09a5c90120896fcf3cde413bcefa31ede8174b577f4f1c7b
  - DEB 0.2.0-1, 53,452,144 bytes, 5773a52f871ec4a13caefd7e9c36f7edf12d6a82f1a919d4811885d4906c24f4
  - RPM 0.2.0-1, 49,860,741 bytes, af9321fb57f30f33126cdf9709bbcd005003a009836e516d9537c1f0fb2f6e47
- CLI pytest 72 passed, zero skipped. Ruff, backend verifier mypy, shell
  syntax, SHA256SUMS and five RPM digest checks passed. Isolated wheel
  install, discovery and removal passed. Both native archives matched
  across 4,799 files. Metadata, exclusions, help, version, assets, helper
  imports and uninitialized doctor exit 2 passed. Configured doctor used
  actual Compose rendering with a fake empty service list.
- Local packaging PASS. Debian 13 offline non-root dpkg unpack, smoke and
  removal preserved synthetic state. Full dpkg configuration UNVERIFIED.
  RPM-family install and removal UNTESTED, no matching cached image.
  Platform owner must check native transactions before distribution.
  No host install, privileged services, real stack launch or publishing.

### L5 — Verified local updates and removal · 2026-12-25

- Local acceptance PASS on the working tree based on 4b495bd. Existing
  update help initially exited 2. Added CLI updates.py with signed native
  package staging, version and runtime comparisons, exact schema checks,
  recoverable activation and binary rollback. Reused backup.py recovery
  and the existing release health and policy checks. Added a read-only
  uninstall preview, tests/test_updates.py, installed wheel smoke checks,
  docs/updates.md and links from CLI and operator documentation.
- A temporary OpenSSL RSA key signed synthetic package pairs. Real dpkg
  alternate-root transactions covered candidate installation, previous
  version reinstall and removal/reinstall with settings and encrypted
  archive retained. Package-manager actions remain with the operator.
  Rejected invalid signatures, missing pin, changed bytes, incompatible
  revision, stale versions, incomplete runtime and invalid backup. Simulated
  service interruption, readiness and capability failures retained recovery
  state. No schema migration, real package replacement or live deployment.
- Fixed the synthetic Debian control directory mode under CI umask 077.
  Final bash scripts/ci.sh cli --cached passed with Python 3.14.10, Ruff,
  87 tests including 15 update tests, zero skips and installed wheel smoke.
  Separate backend scripts.verify_backup passed on private PostgreSQL 16
  with head export, developer denial, authenticated dry run (1.387 s),
  disposable restore (3.589 s wall), 17 table checksums, 12 records and
  corrupt/incompatible archive denial. No production keys or upload.
- Native RPM transactions and live Compose cutover remain UNVERIFIED.
  Update tests substituted service transport, schema and backup responses.
  Destructive purge is a separate explicitly approved operator procedure.
  No user volumes, installation settings or prior L4 artifacts changed.

### L6 · Linux compatibility matrix v1 · 2026-12-25

- BLOCKED for full support. Base 4b495bd with existing worktree edits.
  See docs/linux-compatibility.md for the 0.2.0-1 artifact hash, runner
  versions, commands and separate VM and container evidence. No distribution
  or architecture is marked supported.
- Extended scripts/verify-deb.sh and added scripts/linux-smoke.py. Corrected
  the test PATH, reproduced the image layout in temporary storage and
  checked the mixed snapshot as two groups containing three records.
  Kali 2026.3 VMware amd64 (Python 3.14.8) and Debian 13 amd64 container
  (Python 3.14.11) passed alternate-root unpack, headless loopback dashboard,
  health, JSON 404, one synthetic parser observation, four in-memory export
  formats, removal and retained user marker. All three L4 checksums passed.
- Kali clean CLI job passed 87 tests including 15 signed update cases,
  zero skips. Fresh wheel install, headless URL and uninstall passed.
  Synthetic dpkg upgrades used mocked services. Separate R5 guarded source
  run passed 14 configuration tests, one Chromium journey and seven private
  report tests with two warnings, no skips. PDF and JSON matched between
  CLI and browser after synthetic imports. Disposable teardown passed.
- Full cached release startup stalled during database image build. Interrupted
  only that project and confirmed teardown. Shared the Python build context
  with postgres and disabled both build networks in scripts/release-cached.yaml.
  Added regression assertions in frontend/tests/release.mjs. Compose render
  checks, ESLint, Prettier, Python Ruff, shell syntax and local links passed.
  Automatic approval review blocked the rerun due to exhausted workspace
  credits. Release recreation remains UNVERIFIED.
- Workspace owner must restore credits for the rerun. Platform owner needs
  clean rebootable guests and a real signed upgrade pair for native lifecycle
  testing. Ubuntu, Fedora, Mint, Parrot, Rocky, Arch and arm64 untested.
  No reboot, host package install, publication or deployment performed.

### L6 resumed · 2026-12-25 · Linux matrix v1.1

- Base 4b495bd plus the existing working tree. Supersedes only the earlier
  approval and recreation blockers. The corrected cached release command
  ran successfully. No additional workspace credits action is pending.
  Overall L6 remains BLOCKED on complete guest lifecycle evidence.
- Repeated bash scripts/verify-release.sh --installed. Both offline builds
  completed, 601 frontend dependencies matched and Chromium 159.0.8154.6
  passed one local release journey on port 33555. Confirmed login, CSRF,
  synthetic findings, CLI agreement, WebSocket delivery, mock-only AI,
  service recreation with retained session, PostgreSQL and Redis state,
  history and import replay, key recovery, deletion, logout and teardown.
- All three L4 checksums matched. Repeated alternate-root packaged checks
  passed on Kali 2026.3 amd64 VMware and Debian 13 amd64 container. Python
  3.14.8 and 3.14.11 respectively. Headless CLI, loopback URL, parser and
  separate in-memory HTML, JSON, SARIF and PDF exports passed on both.
- Added scripts/verify-linux-upgrade.sh. On Kali, tested full DEB files in a
  disposable dpkg root using installed prerequisite metadata. Corrected the
  first trial's missing prerequisite file lists. Final test verified a
  temporary OpenSSL-signed manifest, installed 0.2.0-1, upgraded to a local
  fixture 0.2.1-1, checked runtime hashes, post-upgrade loopback and formats,
  previewed removal, removed, reinstalled and removed with marker retained.
  No changes to checkout versions, installed host packages or original DEBs.
- Repeated bash scripts/ci.sh cli --cached. Ruff, 87 tests, wheel installation,
  headless URL and uninstall passed. Repeated backend verify_test --r5.
  14 guard tests, one Chromium workflow and seven report tests passed with
  two warnings, zero skips, matching PDF/JSON and successful teardown.
- docs/linux-compatibility.md records scope and hashes. No clean disposable
  rebootable VM or other matching distribution runner was available. Native
  activation across a populated database and OS reboot remain unverified.
  Platform owner needs to supply isolated guests and authorize their reboot.
  No supported combinations declared. No phase advancement.

## 2026-12-25 · L6 v1.2 · Disposable VM workflow · BLOCKED

Base 4b495bd plus existing working changes. Added docs/linux-vm.md and
updated docs/linux-compatibility.md section F. scripts/l6-guest.sh uses a
verified private disk copy and disables guest networking. scripts/l6_vm.py
checks six ordered stages, guest identity, changed boot ID, native ownership,
signed runtime, continuity and retained storage. Guest package transactions
and reboot remain explicit administrator actions.

- scripts/test_l6_vm.py passed 8 tests, zero skips, including a fake QEMU
  launcher. Bash syntax, Python Ruff lint/format and frontend ESLint and
  Prettier passed. Noninteractive guest execution refused.
- scripts/verify-linux-upgrade.sh --bundle deb produced the local test
  pair. OpenSSL verified its signature and SHA-256 matched both DEBs in
  the matrix. No release signing credentials used.
- The --populated drill on Kali 2026.3 amd64 used scripts/l6_populated.py,
  scripts/l6_fixture.py and frontend/tests/linux-vm.mjs. Four Chromium
  checkpoints passed with matching CLI PDF/JSON bytes and identical stored
  records across service restart, signed same-schema fixture activation
  (0.2.0-1 to 0.2.1-1) and reinstall. Encrypted backup staging and
  disposable project teardown passed. Package changes used a private
  dpkg root. No host installation or OS reboot.
- Platform owner blocker remains. No separate guest, QEMU or KVM device,
  rpm or rpmbuild available. Zero of four complete guest paths executed.
  Kali, Debian, Ubuntu and Fedora need isolated native runs. No support
  claim or advancement. Resume L6 with the guest procedure.

## 2026-12-25 · L7 · Local candidate 01 · BLOCKED

Base 4b495bd230ac3809028697dd75df191386deef51 with working changes.
See [release record](l7/README.md) for phase evidence, commands, limitations
and recovery. Input list SHA-256
`2ea0ce8053f59f292b08bbe16eb4de3b764d99c57c0c9edeb8202c9e54352307`.
scripts/l7_manifest.py verified 282 build inputs, three locks, inventory
and package hashes. A changed input list was denied. Two offline builds
matched byte for byte. Wheel installation and removal passed.

- scripts/verify-candidate.sh used a clean Kali amd64 alternate package
  root, generated head and local Compose stack. Doctor, login, synthetic
  import, reviewed temporary exception, report, stop/start and fresh login
  passed. The same audit ID and identical private CLI and Chromium PDF/JSON
  files survived. Debian 13 container userspace smoke passed separately.
- A terminal interruption invalidated three running sessions. Removed only
  the two identified interrupted test projects. Completed retries passed,
  including deployment policy, D5 and A5 with the local mock, R5 with AI off,
  O8 application checks and B6 restart. All eight cached CI jobs returned 0.
  557 unit, 36 top-level, 87 CLI and 57 frontend tests passed. S8 passed 167
  overlapping tests. Playwright mock-api 23, demo 5, ws-delivery 2, B6 1,
  R5 1. No unexpected skips. Two real host isolation checks excluded.
- P2 10, P4 46 plus outage and recovery, P7 guide, L3 first head retries
  and eight L6 guard tests passed. P3 verified 12 records and 17 checksums.
  P6 risk check passed with two medium risks open. No live AI or scanning.
- Platform owner must finish L6 on dedicated guests. No full native VM
  path, RPM candidate, distinct signed upgrade pair or hosted CI proof.
  No supported configuration. No publishing or production signing.

## 2026-12-26 — Reference-based workspace redesign

- Based on 74e7224. Adapted the local design guides and HTML examples to
  the React layout, login, dashboard and project evidence workflows.
  Workspace search uses authorized projects and role-filtered routes.
  Dashboard activity uses recorded progress. Active status no longer
  implies scope approval. Unavailable findings remain unavailable.
- Registration uses the signed-in owner. The offline release goes from
  project creation to its findings and clears the submitted draft.
  It skips DNS and assessment steps. No execution capability was added.
- `bash scripts/ci.sh frontend --cached` passed in a disposable copy.
  Typecheck, lint, one suite guard, Vitest 57/57 across 13 files,
  mock-api 24/24, demo 5/5, no skips. Both builds passed with a Vite
  chunk size warning. At 375 px, nine demo pages had no page overflow.
- `bash scripts/verify-release.sh --installed` passed with Chromium
  159.0.8154.6, generated accounts, local API, temporary storage and
  a mock provider. Checked registration, owner, draft removal, project
  selection, evidence, role access, restart, socket delivery and teardown.
- From backend, `.venv/bin/python -m scripts.verify_test --r5` and
  `.venv/bin/python -m scripts.verify_test --b6` each passed one Chromium
  journey with zero skips and 14 setup checks. R5 also passed seven
  report tests with two warnings. Browser and CLI exports matched.
  B6 verified all six wizard settings after restart, denial, audit,
  pipeline labels, findings recovery and logout. Initial port guard
  refusals cleared after waiting for loopback connections to expire.
  Both disposable projects were torn down.
- Local verification only. No real scanning, live provider, publishing,
  or installed package changes. Existing L7 artifacts predate this work.
  Native Linux acceptance remains open.

## 2026-12-27 — N01 · Failed revision matched

Actions run 51982191585, attempt 1, check suite 140524881563, and local
HEAD all identify 15a1e08960baa7ca9aba5bc076949d29e85194f8. The ZIP was
unavailable locally. Direct Actions job evidence showed six green jobs.

| Failed job | Evidence from Actions |
| --- | --- |
| reports | 14 guards and 12 R2 cases passed with 3 warnings. PDF layout then failed because pdftotext was absent. |
| packages | CLI wheel verification failed. The shared exception covers both nonzero exit and canary detection. Cause undetermined. |
| acceptance | Ran and failed because two of eight prerequisites failed. |

Pre-existing edits in .github/workflows/ci.yml, scripts/ci-job.sh and
backend/scripts/verify_packages.py differ from the run. scripts/ci.sh and
both pyproject.toml files match. The edited package job requires untracked
backend/scripts/test_package_build.py. Local CI includes untracked sources.

From the repository root, bash scripts/ci.sh packages --cached passed
three diagnostics, both wheels and 46 assets. bash scripts/ci.sh reports
--cached passed 14 guards, 12 R2 cases with three warnings, teardown and
16 PDF pages with 96 groups. No skips reported. A separate git archive
of HEAD passed inspect_packages(wheel_only=True) locally (21926 bytes).
Hosted recovery remains unverified. No CI gates or implementation changed.

## 2026-12-27 — N02 · Existing CI repair verified locally

HEAD 15a1e08960baa7ca9aba5bc076949d29e85194f8. AEGIS-CI-Repair.patch
already present. Forward check failed on existing edits as expected.
Check against the clean index and reverse check against the working tree
both passed. No patch reapplied. Reviewed .github/workflows/ci.yml,
scripts/ci-job.sh, backend/scripts/verify_packages.py and the untracked
backend/scripts/test_package_build.py (all 47 lines match the patch).
The test must accompany the tracked edits in any future revision.

Bash syntax and Git whitespace checks passed. All nine jobs and the
acceptance block are preserved. No lock, version or release changes.
Four stubbed Poppler availability cases passed without host installation.
Both cached CI jobs passed locally. Packages ran three diagnostic tests,
built CLI and backend wheels (21926 and 1774 bytes) and 46 frontend files.
Reports passed 14 guards and 12 R2 cases with three warnings, teardown and
16 PDF pages with 96 groups. No skips reported. Hosted runner provisioning
and recovery remain unverified. The original wheel cause is still unknown.

## 2026-12-27 — N03 · Mandatory PDF verification

HEAD 15a1e08960baa7ca9aba5bc076949d29e85194f8 plus the existing N02
working-tree repair. No implementation edits. Kali poppler-utils 26.11.0-3
provided /usr/bin/pdftotext and /usr/bin/pdftoppm. Four stubbed combinations
of tool availability passed against the Ubuntu reports step. Hosted package
installation remains unverified.

Both guarded loopback ports were free. From the repository root,
`bash scripts/ci.sh reports` with a temporary offline-only uv wrapper
exited 0. Passed 14 guards, migration, connections, 12 R2 tests (14.52 s,
3 warnings, no skips), project teardown and mandatory PDF verification.
The synthetic fixture had 96 distinct group IDs and 96 references. All
were found, no canary appeared in extracted text, and all 16 rasterized
pages contained visible content with a clear 28-pixel perimeter at 72 dpi.
The assertion remains more than one page. A separate disposable R2 replay
with a temporary pytest_warning_recorded hook counted only class names:
3 SADeprecationWarning, 12 passed, no skips, teardown passed. No warning
messages retained. No hosted rerun or publication.

## 2026-12-27 — N04 · Offline wheel discovery

HEAD 15a1e08960baa7ca9aba5bc076949d29e85194f8 plus the existing N02
repair. Used git archive HEAD inputs and the working-tree verifier in
a temporary checkout. Copied the already available Python 3.14.10 runtime
into isolated XDG storage. Empty temporary home, only uv 0.13.13 on
PATH, downloads disabled, local cache. Ran uv sync --locked --offline
once per project and uv lock --check --offline in each. Both passed.
Checked both uv_build pins, README files (backend file is empty in Git),
source modules and locks. CLI module is aegis_cli.

The in-place CLI uv build --offline --wheel exited 0. Ran inspect_packages
with wheel_only=True twice from the synced backend interpreter at the
same staging path with one synthetic marker. All ten input files matched
by SHA-256. HEAD exited 2 in uv with no interpreter found. The existing
sys.executable repair exited 0. No marker or warning in either build's
output. This reproduces a failure mechanism locally. The old hosted
diagnostic cannot establish its historical cause.

From the root, bash scripts/ci.sh packages exited 0 with disposable HOME,
offline uv and npm wrappers and cached inputs. No --cached fallback.
Three diagnostics, P6 policy, marker checks, 601 frontend lock entries,
CLI and backend wheels (21926 and 1774 bytes) and 46 release assets
(1708833 bytes) passed. No skips or warnings reported. The test module
remains untracked. Hosted execution pending. No implementation changes.

## 2026-12-27 — N05 · Private package failure diagnostics

HEAD 15a1e08960baa7ca9aba5bc076949d29e85194f8 plus the existing repair.
A synthetic nonstandard folder name was echoed by _run_build. The normal
callers supply fixed names. No production disclosure established. Restricted
stage labels, rejected unknown executables, and handled BuildFailure at the
entry point without traceback paths. _failure_reason retains fixed causes.

From backend, .venv/bin/python -B -m unittest scripts.test_package_build
passed 9 tests. Four separate synthetic subprocess checks verified exact
public streams and verifier exit 1 for missing interpreter, unknown error
and marker on child exits 0 and 7. Focused Ruff and mypy passed. Focused
mypy noted unused dependency sections. From root, bash scripts/ci.sh backend
with offline uv passed lint, mypy (151 files), 14 guards, migration,
connections, 557 unit tests in 98.25 s and teardown. No skips or warnings
reported. The diagnostic test module remains untracked and is run by the
packages job separately from backend. No hosted run or publication.

## 2026-12-27 — N06 · Commit comparison · FAIL

Reviewed main at 15a1e08960baa7ca9aba5bc076949d29e85194f8. The wrapper
selected 444 tracked inputs and 445 developer inputs. The extra file is
backend/scripts/test_package_build.py. The workflow, ci-job.sh, package
verifier and progress log already differed from HEAD. N06 added clean
replay instructions to CONTRIBUTING.md. No change to jobs or acceptance.

Ran bash scripts/ci.sh all sequentially without --cached in a fresh
single-branch local clone and then the developer tree. Pinned uv 0.13.13,
Python 3.14.10 and Node 24.22.2, temporary homes, local uv and npm caches,
offline wrappers, installed Chromium and disposable Docker services.
The Python runtime was supplied for locked sync with no second matching
Python on PATH. An earlier attempt stopped at CLI (73 passed, 14 dpkg
fixture errors) before migrations, reports and packages. Restoring system
tool directories cleared those errors. The following complete runs each
reached all eight jobs. Actions metadata was queried for the same SHA.

| Job | Clean | Developer | Actions 51982191585 | Local evidence |
| --- | --- | --- | --- | --- |
| frontend | PASS | PASS | PASS | 1 guard, 57 Vitest, 24 mock-api, 5 demo, two Vite chunk warnings |
| backend | PASS | PASS | PASS | Ruff, 151 mypy files, 557 unit |
| ws-delivery | PASS | PASS | PASS | 2 Chromium |
| integration | PASS | PASS | PASS | 2 readiness, 36 top-level with 9 warnings, 1 B6 |
| cli | PASS | PASS | PASS | 87 tests, wheel smoke and uninstall, hardlink warning |
| migrations | PASS | PASS | PASS | 4 disposable cases |
| reports | PASS | PASS | FAIL | 12 with 3 warnings, Poppler available, 16 pages and 96 groups |
| packages | FAIL | PASS | FAIL | HEAD ambiguous CLI build error. Developer 9 tests, P6, wheels 21926 and 1774 bytes, 46 assets |
| Aggregate | 7/8 exit 1 | 8/8 exit 0 | 6/8 acceptance failed | No green committed candidate |

Guarded suites also passed 14 setup checks per invocation. No unexpected
skips reported. Host isolation and live orchestration remained excluded.
The old generic error does not identify a unique cause. A reviewed commit
containing the repair and test is required for a fresh clone replay and
one green hosted run. No staging, commit or push.

## 2026-12-28 — N07 · CLI selection and stopped-state diagnostics

Base 15a1e08960baa7ca9aba5bc076949d29e85194f8. The shell resolved a
different launcher from the checkout CLI. Its version was not established
and it was not executed. Doctor now reports version, mode and manifests
and warns if PATH selects a different launcher. Improved missing root,
managed port, Docker and stopped-service messages without altering status
JSON fields or exit codes. Documented source and native launcher selection.

The initial manifest check broke 14 disposable package update tests.
Restored managed lookup precedence. From the repository root with an
isolated home and offline uv, bash scripts/ci.sh cli passed Ruff, 90 tests,
wheel installation, headless URL and removal. No skips or warnings reported.
Ran the CLI portion of scripts/verify-operator.sh in its disposable fixture
through the stopped status check. Version 0.2.0, help, development and
release URLs including 9876, release doctor and status 5 passed. Compose
rendering used synthetic inputs and ps was stubbed. Fake stop calls retained
volumes. No existing installation, daemon state or volume data verified or
changed. No staging or push.

## 2026-12-28 — N08 · Managed first run and restart

Base 15a1e08960baa7ca9aba5bc076949d29e85194f8 with existing local edits.
Used a fresh source copy without environment files, temporary HOME and
XDG storage, generated credentials, a private no-echo PTY and a free
loopback port. Offline locked sync, npm ci and release build matched
601 lock entries. Vite warned about chunk size. Supplied local dashboard
and Python build contexts only for Compose up with no build network and
pull disabled. No live AI or target activity.

Managed preflight passed. Two initial fixture attempts stopped during
PostgreSQL startup before prompting. The temporary extraction had made
SQL files 0600. Restoring source permissions and readable build inputs
in a fresh private fixture resolved startup. Exact database error unproven.
The final CLI run used --release --port PORT with preflight, interactive
init, repeat init, start, status --json, doctor, dashboard, stop, stopped
status, preflight, start, status, doctor, dashboard, repeat init and stop.
Both stops produced status exit 5. Both starts confirmed ready, runtime
policy and the selected numeric loopback dashboard origin.

scripts/l6_fixture.py checkpoint and frontend/tests/linux-vm.mjs passed
twice in Chromium 159.0.8154.6. A new login recovered the same installation
UUID/head, owned project, synthetic import batch, finding, report and
private PDF/JSON hashes. Database checks found exactly one user, one active
head matching the installation UUID and one initial-head audit event.
Settings, metadata and completion marker had unchanged digests, inodes,
mtime and mode 0600. Separate synthetic legacy checkout passed doctor and
status 5 with real Compose rendering and a stubbed empty ps. No legacy
init, settings changes or managed data creation. No skipped checkpoints.
Verified disposable project teardown and removed temporary data.

Recovery follows docs/operator-guide.md First run and Diagnose and recover.
Keep the original account, checkout, port and private XDG location. Resume
interrupted init only with intact matching storage. For missing state stop
and recover the matching protected settings and volumes together. This
does not establish native VM reboot, live legacy persistence or hosted CI.

## 2026-12-28 — N09 · Offline runtime contract

Base 15a1e08960baa7ca9aba5bc076949d29e85194f8 plus existing local changes.
The backend wheel packages the placeholder backend:main. The runtime uses
app.release:app from copied application sources. See docs/packaging.md.
The packages job now calls scripts/package.py check, retaining the wheel,
asset and privacy checks and staging the native payload. Native builds run
a positive check before packaging. The isolated child uses synthetic settings,
no service lifespan, offline Alembic SQL, in-process HTTP and shipped dependencies.

From the repository root, bash scripts/ci.sh packages --cached passed on
Python 3.14.10. Nine unit tests, P6 policy, 601 lock entries, CLI 22508
bytes, backend placeholder 1774 bytes and 46 assets (1708833 bytes).
Verified API health, SPA deep link, referenced JS/CSS, API 404 and offline
migration rendering. Alembic reported 16 revisions, head c32bb1a980dc.
Built a temporary DEB with backend/.venv/bin/python scripts/package.py deb,
extracted with dpkg-deb -x and repeated verify_runtime on the payload.
Both negative checks rejected a copy missing app/release.py with the
specific missing-module exit 3. No test skips or warnings reported. Ruff,
focused mypy, shell syntax and Git whitespace passed. Mypy noted unused
dependency settings. No RPM build (rpmbuild unavailable), image startup,
live storage policy, native installation or hosted run claimed.

## 2026-12-28 — N10 · Workspace access and registration

Working tree based on 15a1e08960baa7ca9aba5bc076949d29e85194f8. Prior local edits preserved.
Reproduced a selected project's name remaining after a scoped 403. Search and picker
pages reused cached membership. The display owner could also substitute for an ID
in review controls. No unauthorized server write was demonstrated.

- WorkspaceSearch and the ProjectPicker callers use the shared authorized list.
  Recheck on navigation, search open, foreground return, scoped 403 and every
  15 seconds while active. Hide pending search results, gate project details and
  restrict activity to listed projects. Only server owner_id counts for owner controls.
  Revocation visibility depends on a new response, with no push guarantee.
- From the repository root, sequential disposable runs on cached locked dependencies
  (601 entries matched) all exited 0. No skips reported.
  - `bash scripts/ci.sh frontend --cached` — one inventory guard, typecheck, lint,
    58 Vitest cases in 13 files, 28 mock API and 5 demo Chromium cases passed.
    Both builds warned about chunks over 500 kB.
  - `bash scripts/ci.sh ws-delivery --cached` — 2 Chromium cases passed.
  - `bash scripts/ci.sh integration --cached` — 14 guards on each of two setups,
    2 readiness/health and 36 top-level tests passed. The wrapper suppressed details
    for 9 warnings. One B6 Chromium journey passed with local API restart, dashboard
    registration, owner identity, draft removal, synthetic coverage exclusion,
    developer denials and logout. Both disposable projects tore down.
- Focused mock-api workspace rerun passed 5 cases including two accounts, Back,
  delayed suggestions, revoked selection, keyboard operation and 375 px overflow
  assertions. A separate temporary release build passed two mock cases using the
  registration assertions from frontend/tests/release.mjs and the owner-switch test.
  Full container release workflow and real-time membership mutation were not run.
  No hosted CI claim. git diff --check passed.

### 2026-12-28 — N10 follow-up · Disposable release verification — PASS

Working tree based on `15a1e08960baa7ca9aba5bc076949d29e85194f8`.
Extended `frontend/tests/release.mjs` and ran `node --check frontend/tests/release.mjs`,
`bash scripts/verify-release.sh --installed` and `git diff --check` from the repository
root. All exited 0. The offline build matched 601 dependency entries. The release
harness emitted 19 PASS checkpoints, zero failures and no reported skips on
Chromium 159.0.8154.6. Vite warned about chunks above 500 kB. Two uv syncs
fell back from hardlinks to file copies.

- Used the compiled release dashboard and real loopback FastAPI, PostgreSQL and
  Redis in a fresh Compose project. Generated accounts and synthetic records only.
  Dashboard registration returned 201 without a client-supplied owner ID. The
  server owner matched the signed-in head. The selected project survived reload
  and the previously observed draft stayed cleared.
- The developer's project GET returned 403 before membership, 200 after grant
  and 403 after revocation. Findings also returned 403. The list retained exactly
  the other project, the developer session returned 200 and the owner retained 200.
  With search open and the project selected, the active refresh cleared its name,
  URL and picker selection without forced navigation. The measured interval from
  committed removal through UI checks and dialog dismissal was 15,262 ms.
  Back and reload kept it unavailable. Width checks passed at 375 px.
- The full harness also passed synthetic dashboard exclusion, restart persistence
  and teardown. A separate Compose project label check found zero remaining
  containers, volumes and networks. No live scanning or external AI was used.
- Limits remain. There is no membership mutation endpoint, so the harness granted
  and removed one disposable database row directly. This verifies real API read
  enforcement, not an administrative removal workflow or its audit trail.
  Refresh is polling-based. The observed delay is one foreground sample, not an
  instantaneous purge or a bound for background tabs. No hosted CI claim.

## 2026-12-28 — N11 · Findings first page — PASS locally

Working tree based on `15a1e08960baa7ca9aba5bc076949d29e85194f8`.
Records previously called findingsService.importedProject and collected every
100-row findings and group page before rendering ten rows. The legacy helper
remains available. BatchComparison still needs the full import selector via
comparisonBatches. Both active reads now pass the query cancellation signal.

The existing readable-project endpoint returns its legacy array by default.
With view=page it returns filtered and total counts, all source options, the
page and its complete groups. Sort is first_seen DESC then UUID DESC. Search
uses public labels and excludes unavailable rule text. Typed filters apply
before paging. Whole-group correlation is still necessary for mergeable
identities. Free-text search visits candidates on the server. Offset paging
is deterministic for unchanged data, not a snapshot across concurrent writes.

From the repository root, `bash scripts/verify-release.sh --installed --measure-findings`
ran on the original and updated product using isolated release builds, real
loopback API, PostgreSQL and Chromium 159.0.8154.6. Generated JSONL singleton
observations, three reloads per size. Counted only findings and group requests,
decoded response body bytes and milliseconds from first such request until
the count and ten rows appeared. No import time, navigation or asset bytes.

| Rows | Requests before → after | Bytes before → after | Before ms | After ms | Median ms |
|---:|---:|---:|---|---|---:|
| 20 | 2 → 1 | 20,492 → 10,332 | 86, 55, 96 | 63, 132, 79 | 86 → 79 |
| 250 | 6 → 1 | 256,206 → 10,336 | 223, 290, 288 | 110, 86, 152 | 288 → 110 |
| 2,000 | 42 → 1 | 2,049,714 → 10,337 | 7820, 6778, 9319 | 144, 301, 100 | 7820 → 144 |

The baseline exited 1 after measurement at credential export. The suppressed
diagnostic did not establish the cause. A dump exceeding the default 1 MiB
capture limit was suspected. Raised only the benchmark dump capture bound to
8 MiB, preserving full inspection. Updated release exited 0 with 20 PASS
checkpoints, including last-row search, empty results, group disagreement,
revocation, CLI compatibility, restart, export and teardown. Both projects
tore down. Vite warned about chunks above 500 kB and uv used copy fallback.

- `bash scripts/ci.sh frontend --cached` passed inventory guard, typecheck,
  lint, 58 Vitest tests in 13 files, 29 mock API and 5 demo browser cases.
  Chromium observed cancellation on project change. Both builds warned about chunk size.
- `bash scripts/ci.sh integration --cached` passed 14 guards on each setup,
  2 readiness/health cases, 37 top-level cases (34 warnings) and B6 Chromium.
  Verified 23 tied timestamps across three pages with exact legacy order,
  off-page matches, full filtered groups, empty results and access denial.
- After these runs, removed deprecated Result.tuples calls from the new query
  and added an expired-rule search assertion. In backend with freshly generated
  guarded settings, temporary services and migrations, ran
  `.venv/bin/python -m pytest -q --tb=no tests/test_scan_honesty.py::{test_evidence_retention_redaction_and_purge,test_finding_page_ties_filters_and_empty,test_project_correlation_keeps_redacted_assets_and_evidence_separate}`.
  All three passed with 7 SADeprecationWarning warnings remaining, down from 36
  on the focused run. The complete gates and timings predate that cleanup.
  `.venv/bin/ruff check app tests/test_scan_honesty.py` and
  `.venv/bin/mypy --explicit-package-bases app tests/test_scan_honesty.py`
  passed (98 files checked by mypy). No skips reported. No hosted CI claim.

## 2026-12-28 — N12 · Initial dashboard transfer — PASS locally

Working tree based on `15a1e08960baa7ca9aba5bc076949d29e85194f8`, preserving
earlier edits. From the repository root, `bash scripts/f6/measure-initial.sh`
built a clean temporary release copy before and after the changes (Node 24.22.2,
601 installed lock entries matched, Chromium 159.0.8154.6). Fresh browser
contexts used a loopback fixture with gzip level 6 for text and unchanged WOFF2.
Static bytes are browser encoded response bodies including HTML, CSS, JS and
fonts, excluding headers, favicon and mock API traffic. The dashboard used a
synthetic authorized project with aggregate findings unavailable.

| Cold route | Static bytes before → after | JS bytes before → after | JS requests |
|---|---:|---:|---:|
| Login | 296,445 → 257,602 | 228,532 → 189,723 | 2 → 6 |
| Dashboard | 441,484 → 348,541 | 333,167 → 240,258 | 12 → 9 |
| Reports | 350,273 → 338,321 | 241,956 → 230,038 | 11 → 7 |

The measured baseline index chunk was 724.65 kB minified (historical review
707.51 kB, difference unexplained). It included the authenticated shell,
Radix UI, login form and schema dependencies. The 311.04 kB dashboard chunk
included Recharts/D3 even with no chart to display. Separate login, shell and
page imports, a standalone Brand, local tooltip provider, on-demand reports
summary and lazy SeverityChart reduced the release index to 436.40 kB.
The deferred chart chunk is 295.41 kB. The 500 kB threshold is unchanged.
The baseline warned about large chunks. Final release, normal and demo builds
did not. An early Reports selector used the wrong label and was corrected.
The module check caught and rejected an intermediate split that loaded the
shell on login. Final checks passed for cold routes, Reports reload, focus,
on-demand summary and absence of eager chart/report modules.

`bash scripts/ci.sh frontend --cached` passed the inventory guard, typecheck,
lint, 58 Vitest tests in 13 files, normal and demo builds, 29 mock API and
5 demo browser cases, zero skipped. The demo asserts chart rendering and
loading completion alongside keyboard, validation, mobile and wizard checks.
`bash -n scripts/f6/measure-initial.sh`, `node --check scripts/f6/measure-initial.mjs`,
frontend changed-file Prettier and `git diff --check` passed.
This compares payloads under controlled compression, not deployed server
compression or latency. Login uses four additional JS requests. WebSocket and
integration projects were discovered only. No hosted CI or live backend claim.

## 2026-12-28 — N13 · Local report preview and replay

Base `15a1e08960baa7ca9aba5bc076949d29e85194f8` with pre-existing working
tree changes. The file picker already separated preview and save. Generic
errors and an unconditional saved message obscured replays. Findings now
explains the selected format, offers discard, names rejected lines and
summarizes duplicates. Authorized preview checks the project replay key.
The save response reports the database insert outcome even after a race.

The following synthetic pairs from `tests/unit/test_import_contract.py`
ran through `test_store_import_adapter_projections` against the local API.
Each left column returned 200 on preview, then created a batch on explicit
save and replayed the same batch. Each right column returned 422 on preview.

| Accepted example | Rejected variant |
|---|---|
| Fixture v1, missing label | version 2 |
| Nmap XML 1.05, IPv4 | XML output version 9.99 |
| httpx JSONL, URL and status | schema_version 99 |
| ZAP single site 2.15.0 | @version 3.0 |
| Nuclei HTTP JSONL | schema_version 99 |
| Semgrep JSON | schema_version 99 |
| Redacted Gitleaks JSON | schemaVersion 99 |
| SARIF 2.1.0 | version 3.0.0 |
| Trivy JSON schema 2 | SchemaVersion 99 |
| Dependency-Check JSON 1.1 | reportSchema 99 |
| testssl.sh JSON | schema_version 99 |
| Sanitized Lynis text | schema_version 99 |

Preview left batch, observation, finding, job and audit counts unchanged.
Twelve saves produced seven findings. Every batch preserved project, actor,
source, digest, parser, synthetic status and unavailable coverage. Each
observation retained its ordinal and 30-day evidence expiry. Replays by a
second authorized actor retained the first actor. Concurrent submissions
produced one creation and one replay. At 65,536 and 65,537 bytes the API
returned 200 and 413. At 64 and 65 Nuclei lines it returned 200 and 422.
Malformed JSON and an extra actor field returned 422.

From `backend/`, `.venv/bin/python -m scripts.verify_test --s8` passed 167.
With generated temporary test settings, disposable PostgreSQL and Redis,
Alembic upgrade to head and guarded connection checks, the focused run was

```bash
.venv/bin/python -m pytest -q --tb=short \
  tests/test_scan_honesty.py::test_import_preview_boundaries \
  tests/test_scan_honesty.py::test_store_import_adapter_projections \
  tests/test_scan_honesty.py::test_import_storage_replay_and_project_access \
  tests/test_scan_honesty.py::test_evidence_retention_redaction_and_purge
```

Four passed, zero skips, three SADeprecationWarning instances. Disposable
teardown passed. Ruff passed on the three affected Python files and mypy
passed on 98 files. No schema, dependency, permission or CI gate changes.

From the repository root, `bash scripts/ci.sh frontend --cached` exited 0.
Lock metadata matched 601 entries. Typecheck, lint, both builds, one Node
test, 58 Vitest tests in 13 files and Chromium mock-api 29 and demo 5
passed with zero skips. The frontend gate discovered ws-delivery 2 and
integration 1 without running those projects. `bash scripts/verify-release.sh --installed`
exited 0 with Chromium 159.0.8154.6 and the real local API. Verified size
limits, discard, partial line 3, malformed JSON guidance, replay with the
same expiry, restart persistence, deletion and disposable teardown.
Two uv hardlink warnings fell back to file copies. No live providers,
targets or hosted checks. `node --check frontend/tests/release.mjs` and
`git diff --check` passed. **N13 PASS locally.**

## 2026-12-28 — N14 · Full local review journey

Working tree based on `15a1e08960baa7ca9aba5bc076949d29e85194f8`.
The initial R5 run passed 14 guards, one Chromium journey and seven report
tests with two warnings. It ended before restart and covered an unrelated
project but did not remove a previously authorized member.

Extended `scripts/b6/reports.ts:verifyReports` and the R5 fixture in
`backend/scripts/verify_browser.py`. The first expanded run stopped at an
incorrect new header assertion. The route sets private, no-store and
`app.main.evidence_response` sets the final response to no-store. The test
now checks that exact response, nosniff and the attachment name. Application
policy and CI gates are unchanged.

From `backend/`, `.venv/bin/python -m scripts.verify_test --r5` exited 0
on the corrected run. Cached local images, temporary configuration,
migration, database and Redis identity checks, production build, API
readiness before and after restart and project teardown passed. Fourteen
guards, one Chromium journey and seven report tests passed with zero skips.
The seven tests reported two warnings. The runner suppresses warning detail.

- Four saved synthetic Trivy batches. The matching pair produced one new,
  one persistent and one candidate resolved with coverage unavailable.
  The omitted finding remained open at revision zero with empty history.
  Versions 2 and 3 yielded two unverified records with explicit inventory
  reasons and no fix action.
- Developer submission and head approval reached task revision 3. A stale
  revision 2 review returned 409. Reload preserved approval and the
  underlying finding stayed open.
- Lost acknowledgement and retry returned one report. Browser and CLI PDF
  and JSON bytes matched each other and their pre-restart copies. CLI files
  were 0600. An authorized developer downloaded the same PDF before restart.
  The fixture removed only that membership during the restart. The same
  session returned 200 for current user and 403 for both downloads. Both
  CLI exports exited 3 without writing output.
- The restarted API advanced only its evidence clock by 31 days. Expired
  evidence returned 410 and empty detail payloads for the evidence field.
  The original comparison then yielded four unverified records. The stored
  report remained within its separate lifetime. This exercised API process
  restart and simulated expiry, without a host reboot or elapsed retention wait.

From `backend/`, `.venv/bin/python -m scripts.verify_test --r4` exited 0.
Fourteen repeated guards and 33 comparison, history, correlation and evidence
tests passed, including partial omissions. No skips or warnings reported.
Teardown passed. Ruff, mypy, Prettier and `git diff --check` passed.
**N14 PASS locally.** No hosted CI or deployment claims.

## 2026-12-28 — N15 · Optional, reviewed AI suggestions

Working base `15a1e08960baa7ca9aba5bc076949d29e85194f8` with prior changes.
Resumed the outstanding browser verification after the filesystem filled.
The first release attempt stopped at startup and its retry hit ENOSPC.
The guarded backend setup initially waited for prior loopback connections
to clear. No port guard was bypassed.

Completed N15 checks retained across the interruption, using disposable
test settings, migrated PostgreSQL and Redis and existing mock transports.
Commands from `backend/` after isolated setup:

```bash
.venv/bin/python -m pytest -q --tb=short tests/unit/test_ai_providers.py \
  tests/unit/test_ai_recommendations.py \
  tests/test_scan_honesty.py::test_private_ai_settings \
  tests/test_scan_honesty.py::test_analysis_consent
.venv/bin/python -m scripts.verify_test --r5
```

The focused run passed 72 tests with no skips or warnings. The AI-off R5
run passed 14 guards, one Chromium journey and seven report tests with
two warnings (details suppressed by the runner), zero skips and teardown.
Private PDF and JSON bytes agreed between CLI and browser across API restart.

| Synthetic case | Observed result |
|---|---|
| Disabled provider | Preview and previously issued ticket denied with 409, no send |
| Missing or non-boolean consent | 422, no send |
| Explicit refusal, then reuse | 403 then 409, no send |
| Changed review revision or provider | 409 before dispatch |
| Mock transport outage | 502, no recommendation |
| Six invalid responses including an unknown field | 502, no recommendation |
| Concurrent use of one ticket | 200 and 409, one mock invocation |
| Evidence deleted during generation | 409, no stale result stored |

The analysis test guarded the normal HTTP transport and checked captured
logs for generated credentials, evidence and provider reply markers.
The API keeps human review independent of finding status and permissions.
A declined ticket is consumed. Withdrawing approval controls subsequent
visibility and cannot recall previously sent data.

The client previously discarded the preview revision. A new service test
failed before revision matching and passed after it. The release browser
also reproduced a developer view still displaying an approved suggestion
12 seconds after withdrawal. The active view now rechecks shared approval
every five seconds against the local API and refreshes on focus. The check
does not trigger generation. Existing session clearing and keyed page
remounts remain in place. AI cache keys include the actor, with project,
finding, revision and role for guidance. Late updates only target existing
entries. These checks do not promise instant removal in suspended tabs.

From the root, `bash scripts/verify-release.sh --installed` exited 0 with
Chromium 159.0.8154.6, a real loopback API and the existing local Ollama
stub. No external browser requests were recorded. No tested ticket,
preview, reply summary or credential markers appeared in backend logs.
Two uv hardlink warnings fell back to copying. Disposable teardown passed.

| Browser state | Verified visibility |
|---|---|
| Disabled or disconnected | Preview disabled or settings unavailable |
| Declined send and simulated quota failure | No new guidance |
| Pending suggestion | Head only, developer receives null and cannot review |
| Human approval | Developer read-only with evidence and uncertainty |
| Withdrawal | Open developer view clears within 12-second assertion, reload returns null |
| Project change and logout | Panel absent on switch, Back remains protected, request returns 401 |
| Deleted evidence | UI hides suggestion, recommendation endpoint returns 409 |

`bash scripts/ci.sh frontend --cached` exited 0. Lock metadata matched 601,
typecheck, lint, production and demo builds passed. Node 1, Vitest 59 in
13 files, mock-api 29 and demo 5 passed with zero skips. ws-delivery 2
and integration 1 were discovered only. The focused frontend command
`npm test -- src/services/ai.service.test.ts` passed four tests including
the additional identity and late-update assertions. Prettier, release
script syntax, Python lint and typing, and whitespace checks passed.
**N15 PASS locally.** No hosted or live provider verification.

## 2026-12-28 — N16 · Release risk review · BLOCKED

Working tree based on `15a1e08960baa7ca9aba5bc076949d29e85194f8`. See
[P6 review](P6_REVIEW.md#n16-update--2026-12-28--local-review-by-codex)
for sources, full digests, update procedure, responsibilities and gaps.
Only the evidence cells of P6-11 and P6-12 changed in the register.
Both remain medium and open. No waiver, package update or image pin.

- P6-11, release engineering. Anonymous public Docker Hub tag records
  agreed with Docker Library repo-info at 1ef50451a596195435273f162532bce414098690
  for four index and linux/amd64 child manifest digests. The metadata
  commit was unsigned. Local Docker inspection found matching Redis
  repository and config digests, different Python and PostgreSQL values
  and no Node image. Publisher attestations and other platforms unverified.
- P6-12, independent dependency reviewer. No approved dated advisory source
  was available. No vulnerability disposition for any of 95 PyPI or 628 npm
  name/version pairs. Two local packages, six bundled entries lacking
  individual integrity, container OS packages and build tools need review.
- Root `python3 scripts/l7_manifest.py --locks-only` reproduced all 754
  entries twice and matched docs/l7/dependencies.json byte for byte.
  Synthetic package parity and four invalid CLI argument checks passed.
  Ruff passed after shortening the option help. `git diff --check` passed.
- Backend `.venv/bin/python -m pytest -q --tb=no tests/unit/test_release_secrets.py::test_package_risk_gate`
  passed once with temporary settings, including high and critical denial
  and missing rows. No skips. The blocking policy is unchanged.
- Root `bash scripts/ci.sh packages --cached` first hit a read-only uv cache
  lock. The retry with local cache access exited 0, nine tests passed.
  CLI wheel 22,508 bytes, placeholder backend wheel 1,774 bytes, frontend
  50 files totaling 1,711,404 bytes. Staged entry point, offline migration
  head, dashboard, missing entry point rejection and P6 policy passed.
- Root `bash scripts/verify-release.sh --installed` exited 0 using the
  existing offline fixture, Chromium 159.0.8154.6, restart and teardown.
  Two uv hardlink warnings used copies. No reported skips. This run used
  cached inputs, without verification of the new upstream image set.

### N16 follow-up · 2026-12-28 · approved advisory sources

The operator approved the GitHub Advisory Database and OSV after the
preliminary inventory-only entry. The [dated snapshot](security/advisories/2026-12-28/README.md)
supersedes the earlier advisory gap and package pass. Public metadata was
retrieved separately from offline builds. No dependency list was submitted.
Initial single transfers timed out. OSV recovery used generation-checked
byte ranges. The incomplete GitHub archive was excluded. Public GitHub
records for matches were checked individually at the pinned database commit.

Python matches introduced open P6-13 (critical), P6-14 (high) and P6-15
(medium). These are locked-version findings, with reachability unresolved.
No waivers or dependency changes. The unchanged `check_risks` rejected P6-13.
Root `bash scripts/ci.sh packages --cached` now exited 1, nine unit tests
ran with one error in `test_offline_uses_running_interpreter` from that
policy denial. No final package build followed. The isolated focused
`test_package_risk_gate` also failed once on the real register, as its
first assertion requires an acceptable baseline. No assertion changed.
The prior runtime rebuild exercised unchanged application inputs only.

Final N16 review. Both generation-checked OSV ZIPs matched published
transfer checksums. The offline matcher read 27,478 PyPI and 234,876 npm
documents. All 723 external pairs were looked up. Five Python affected
records represented three package versions after alias reconciliation.
No npm version matched. Forty-five Python outcomes spanning 13 pairs
still need Git-range review. The three pinned GitHub projections agreed
with OSV on severity and affected bounds. Modification timestamps differ.
Four matcher tests passed, no skips. Two offline runs produced identical
records.jsonl and summary.json. Ruff and final whitespace checks passed.
**BLOCKED** under the existing policy. Release engineering owns P6-11,
independent dependency review owns P6-12, backend security owns P6-13
and P6-14, and reporting owns P6-15. No production pin or waiver.

## N17 — Synthetic recovery and source handoff · 2026-12-28

HEAD 15a1e08960baa7ca9aba5bc076949d29e85194f8 matches the reference.
The recovery checks used the current working tree. The source manifest
uses only the pinned commit. Pre-existing edits remain outside the ZIP.

- From backend, ran `.venv/bin/python -m scripts.verify_backup` with a
  temporary home, clean process environment, PostgreSQL 16 tools and
  private Unix sockets. Initial restricted pg_ctl startup failed. Local
  execution succeeded. The baseline discarded its destination before
  restart. The extended drill passed a CLI dry run in 1.172 s and CLI
  restore in 3.027 s wall time (1.804 s internal). One evidence link,
  13 records and all 17 table checksums matched. Developer denied, head
  allowed. Corrupt and incompatible archives rejected.
- Second empty destination using scripts.recovery.load took 1.758 s
  including setup and comparison. PostgreSQL restart and recheck took
  0.307 s. The project, profile and two audit rows matched the source
  snapshot exactly both times. The chain verified and every table digest
  matched both times. The source alone gained one post-capture receipt.
  Compose transport was substituted. No host reboot or live restore.
- Backend tests/unit/test_backup.py passed 8 tests and CLI
  tests/test_backup.py passed 9. Backend Ruff and mypy passed on
  scripts/verify_backup.py. The four offline tests in
  scripts/test_source_handoff.py passed, including synthetic marker,
  file type and path rejection. No test skips or warnings reported.
- Two runs of `python3 -B scripts/source_handoff.py` to new temporary
  paths produced identical ZIPs (cmp and unzip -tqq passed). Existing
  output was refused and remained unchanged. 424 files, 2,900,932 bytes,
  three lockfiles and only four example environment files. See
  [the allowlist and hashes](handoff/15a1e08.manifest.json).
  Local historical review only. No publication or release gate change.

## N18 — Local candidate 02 · 2026-12-28

Reference 15a1e08960baa7ca9aba5bc076949d29e85194f8. Local candidate
42c80a84c4fe86b21e45e32ff632c07f10ca3a76, CLI 0.2.1. See the
[build record and test-signing plan](N18.md) and [manifest](l7-local-02/manifest.json).
01 remains unchanged. Both original hashes and all 282 inputs matched
the historical record at 30bc398. The N17 handoff remains historical.

Approved offline removal of python-jose, ecdsa, pyasn1 and rsa resolved
P6-13 and P6-14 in new builds. Retained registry records compared equal.
Clean sync confirmed absent imports. Guarded B3 passed 14 preflight and
25 authentication/security tests, with teardown. Release secrets and policy
passed 13 tests, repeated in the clean candidate copy. Missing P6-13 through
P6-15 rows now fail. Handoff 4, manifest 2 and advisory matcher 4 passed.
Focused Ruff and mypy passed after correcting a long line.

Cached CLI passed 90 tests, packages 9 and staged runtime checks, reports
14 guards and 12 R2 tests with 3 warnings (categories suppressed by runner).
PDF passed 16 pages, all 96 IDs and references, margins and canary checks.
No reported skips. Earlier interrupted CI was excluded. An initial automatic
approval review could not run due to credits. A private offline cache avoided
shared cache writes. The restricted runtime probe timed out at 60 s and
restricted dpkg rejected ownership metadata. Approved local retries passed
with unchanged checks and disposable paths. Two clean clones produced
identical DEBs, CLI wheels and manifests. Compared 287 inputs to Git blobs
including Brand and SeverityChart. DEB inspection confirmed retired packages
absent. Alternate-root unpack, fixture, local dashboard and removal passed.

Local wheel and DEB reproducibility PASS. Upgrade and distribution BLOCKED.
No rpmbuild, signed pair, compatibility sign-off, VM or reboot result.
P6-11 image provenance, P6-12 independent dependency review and P6-15
Pillow remediation remain open. No waiver, production signature or push.
