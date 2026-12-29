# Contributing and verification

Use the [developer setup](docs/dev-setup.md) for development settings and the
[operator guide](docs/operator-guide.md) for the compiled stack. Historical
commands in [progress](docs/progress.md) describe individual revisions.
Keep test inputs synthetic, providers mocked and network testing disabled.

## Check the guides offline

From **the repository root**, with Git, Bash, cached Python dependencies,
the installed frontend dependencies, Playwright Chromium and Docker Compose
v2 available, run the following. No running application or daemon is needed.

```bash
bash scripts/verify-operator.sh
```

Expect CLI help and dashboard URL checks, stopped-stack status 5, CLI tests,
configuration and readiness checks, collection, parser fixtures and a Chromium
print check with zero requests. The script uses temporary source copies and
generated credentials, renders Compose, and substitutes an empty container list.
It never starts or stops an installation. It uses the existing frontend
dependency directory for the offline preview. The source setup is temporary
pending L6. At L6, verify the delivered artifact on a clean host and update
the README, operator guide and CLI installation examples together.

## Guarded test configuration

From **backend/** after the locked sync, choose either check. These commands
do not launch services.

```bash
.venv/bin/python -m scripts.verify_test --b1 --preflight
.venv/bin/python -m scripts.verify_test --o7 --preflight
```

The first checks development Compose rendering, startup settings and mocked
outages. The second classifies collected tests. Collection is not execution.
The runner renders `tests/test.env.example` into a private temporary file,
sets `AEGIS_TEST_ENV_FILE` and generates an independent signing key.
`tests/conftest.py` validates guarded destinations before application imports.
Preserve existing `.env.test` files. Reject development URLs and missing files.

| Setting | Required test value |
| --- | --- |
| APP_ENV | test |
| DATABASE_URL | PostgreSQL via psycopg, security_test on aegis_test at 127.0.0.1:55432 |
| REDIS_URL | Authenticated 127.0.0.1:56379 database 0 |
| CELERY_BROKER_URL and CELERY_RESULT_BACKEND | Same Redis, databases 1 and 2 respectively |
| SERVICE_AUTH_SECRET | Generated 64 lowercase hex characters |

The service jobs require the local Docker socket, Compose v2 with `--wait`
and free guarded ports. Each creates PostgreSQL and Redis under a random
project name and uses tmpfs. Teardown targets only that project. Never run
unfiltered integration discovery as a service test command.

If interrupted before teardown, use the exact printed project name and same
local Docker socket. From `backend/`, replace the placeholder below only after
confirming the project belongs to that run. The placeholder passwords only
allow Compose to parse the manifest during teardown.

```bash
POSTGRES_PASSWORD=unused REDIS_PASSWORD=unused docker compose --env-file /dev/null \
  -p '<printed-aegis_test_project>' -f tests/compose.test.yaml down --timeout 10
```

## P5 repeatable CI and O7 integration gate

The workflow runs each job separately on Linux. Use uv 0.13.13 with
Python 3.14.10, Node 24.22.2, npm,
Docker Compose v2 and Poppler (pdftotext and pdftoppm). Installation needs
access to the locked dependencies, test images and Playwright Chromium.
For a local replay from **the repository root**, first check the cached
PostgreSQL 16 Alpine and Redis 7 Alpine images, uv cache, installed Chromium,
and frontend/node_modules. Compose can attempt an image pull if missing.

```bash
bash scripts/ci.sh all --cached
```

Expect one PASS per required job. The runner stops at the first failure.
This mode compares installed versions and integrity metadata against package-lock.json. It does
not rehash the installed tree. Hosted tests always run npm ci where required.

Each job copies tracked and non-ignored source files into a private temporary
directory. Include new source files in the reviewed change before expecting
the hosted checkout to match. Jobs start with an allowlisted environment,
private config directory and no inherited API keys or deployment tokens.
Database jobs use the Phase 01 generator, a unique Compose project and tmpfs.
Local jobs run sequentially. After teardown the next job allows up to 65 seconds
for the guarded ports to become free. Occupied ports block the job.

| Required job | Gate |
| --- | --- |
| frontend | Typecheck, lint, Vitest, production builds before mock-api and demo previews on 4174 and 4173 |
| backend | Ruff, mypy, guarded collection and unit tests |
| ws-delivery | Two socket fixture builds and loopback previews |
| integration | Readiness, Celery health, both top-level pytest modules, B6 local API browser and restart |
| cli | Lint, pytest, wheel installed with locked runtime dependencies, unconfigured doctor and status |
| migrations | Fresh, previous-revision, repeat upgrade and disposable rollback via --b2 |
| reports | R2 offline exports, queue and access tests, PDF text and raster checks |
| packages | Synthetic canary and sample login checks on both wheels and the compiled release dashboard |

The workflow's `acceptance` job requires all eight successes. The package job
blocks open high and critical risks in the [risk register](docs/P6_RISKS.csv). No publishing
step runs. `backend/scripts/verify_test.py` requires both test_scan_honesty.py
and test_ws_delivery.py, classifies integration aliases and refuses collection
skips. The Playwright checker
requires the configured projects to be nonempty and checks executed counts.
Live orchestration is discovery-only. B6 uses an independent synthetic
fixture. The CI runner does not print raw browser errors or upload traces.

### Replay one reviewed commit

Developer mode uses `git ls-files -co --exclude-standard`. It copies modified
files and non-ignored additions in the selected paths. A new test can pass
locally even when the commit omits it. Compare the developer run with a
fresh local clone before attributing results to a commit.

From the repository root, use the same pinned Linux tools and offline
dependency caches for both runs. Preload the two test images and the
Playwright browser revision. Use an isolated test account or temporary
home. Keep standard system tool directories available to the disposable
Debian package tests. Check `command -v ldconfig start-stop-daemon` before
running them. The wrapper clears inherited variables, so enforce offline
uv and npm through the tools on PATH. Make the pinned Python available to
the initial locked sync in isolated storage. Avoid a second matching
interpreter on PATH that could mask staged wheel discovery failures.
Omit `--cached` to run `npm ci` from the
lock in each applicable job. Run sequentially with the guarded ports free.

For the current main tip, compare the printed SHA with the reviewed SHA
before continuing. The temporary clone excludes uncommitted repairs.

```bash
git rev-parse HEAD
git status --short
```

```bash
(
  set -euo pipefail
  sha=$(git rev-parse --verify HEAD)
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  git clone --quiet --no-local --no-tags --single-branch --branch main . "$work/repo"
  cd "$work/repo"
  test "$(git rev-parse HEAD)" = "$sha"
  test -z "$(git status --porcelain --untracked-files=all)"
  bash scripts/ci.sh all
  test -z "$(git status --porcelain --untracked-files=all)"
)
```

Run `bash scripts/ci.sh all` separately from the original repository root
for the developer comparison. Record each run's first failure and which
jobs never started. Keep individual retries separate. Hosted acceptance
requires all eight jobs and acceptance to succeed in one Actions run for
the same full SHA.

### Separate release evidence

The host checks remain required for release. The offline jobs cannot certify
`test_egress_real.py` (host nftables changes), `test_worker_supervisor_real.py`
(real job container and bridge), or the Playwright `integration` project
(live orchestration requiring unsupported network policy). CI inventories
these checks without starting them. Never substitute a demo result for host
verification. See `docs/progress.md` for the last measured inventory.

## Phase-group commits

When a related group of phases passes its acceptance checks, create a
local commit for that group. Include its tests and sanitized evidence in
`docs/progress.md`. Report blocked gates separately and never describe a
partial release as accepted.

Review the staged diff and run `git diff --cached --check`. Keep unrelated
edits, environment files, private evidence and generated packages out of
the commit. Use an imperative subject such as
`fix(reports): preserve project access checks on export`. Explain the
reason, phase IDs and verification in the body. Report the resulting
commit ID. Pushing, tagging and publishing require separate authorization.
