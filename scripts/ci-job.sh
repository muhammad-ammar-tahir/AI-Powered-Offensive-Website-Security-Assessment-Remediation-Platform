#!/usr/bin/env bash
# Called only by ci.sh inside the disposable tree.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $PWD == /tmp/aegis-ci-* && ! -e .git ]] || exit 2
root=$PWD
umask 077
[[ $(uv --version) == 'uv 0.13.13'* ]]
export UV_PYTHON=3.14.10
if [[ $2 == --cached ]]; then export UV_OFFLINE=1; fi
sync_python() {
  (cd "$1" && uv sync --quiet --locked && .venv/bin/python -V)
}
verify() {
  # A previous disposable project can leave TCP sockets in TIME_WAIT.
  # Wait for exclusive binds. Never stop a listener or change guarded ports.
  (cd backend
   .venv/bin/python - <<'PYTHON'
import socket
import time

for attempt in range(66):
    try:
        for port in (55432, 56379):
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", port))
        break
    except OSError:
        if attempt == 65:
            raise SystemExit(f"FAIL guarded loopback port {port} unavailable") from None
        time.sleep(1)
PYTHON
   .venv/bin/python -m scripts.verify_test "$1")
}
case $1 in
  backend|ws-delivery|integration|migrations|reports|packages) sync_python backend ;;
esac
case $1 in
  cli|packages) sync_python cli ;;
esac
case $1 in
  frontend|ws-delivery|integration|packages)
    cd frontend
    [[ $(node -v) == v24.22.2 ]]
    if [[ $2 == --cached ]]; then
      cp -a "$3/frontend/node_modules" .
      node ../scripts/check-installed.cjs
    else
      npm ci --no-audit --no-fund
      if [[ $1 != packages ]]; then node_modules/.bin/playwright install chromium; fi
    fi
    export VITE_DEMO_MODE=false VITE_API_BASE_URL=/api/v1
    cd ..
    ;;
esac
case $1 in
  backend)
    (cd backend
     .venv/bin/ruff check app tests scripts/{verify_test,verify_packages}.py
     .venv/bin/mypy --explicit-package-bases app tests scripts/{verify_test,verify_packages}.py)
    verify --unit ;;
  migrations) verify --b2 ;;
  reports)
    echo 'BEGIN reports / R2 integration'
    verify --r2
    echo 'BEGIN reports / PDF layout'
    (cd backend && .venv/bin/python -m scripts.check_report_pdf) ;;
  packages)
    echo 'BEGIN packages / offline verification'
    (cd backend
     .venv/bin/python -c 'import sys; assert sys.version_info[:3] == (3, 14, 10)'
     .venv/bin/python -m unittest scripts.test_package_build
     .venv/bin/python ../scripts/package.py check) ;;
  cli)
    cd cli
    .venv/bin/ruff check src tests
    .venv/bin/python -m pytest -q --tb=short
    uv build --offline --wheel
    UV_PROJECT_ENVIRONMENT="$root/smoke" uv sync --quiet --locked --no-dev --no-install-project
    uv pip install --python "$root/smoke/bin/python" --no-deps dist/*.whl
    cd "$root/smoke"
    test "$(bin/aegis --release dashboard)" = "http://127.0.0.1:8765/dashboard"
    bin/aegis --version
    bin/aegis --help >/dev/null
    bin/aegis status --help >/dev/null
    bin/aegis doctor --help >/dev/null
    bin/aegis preflight --help >/dev/null
    bin/aegis init --help >/dev/null
    bin/aegis update stage --help >/dev/null
    bin/aegis update rollback --help >/dev/null
    bin/aegis uninstall --preview | grep -F "Preview only" >/dev/null
    export AEGIS_ROOT="$PWD"
    rc=0
    bin/aegis doctor >/dev/null 2>&1 || rc=$?
    test "$rc" = 2
    rc=0
    bin/aegis status --json >status.json || rc=$?
    test "$rc" = 2
    bin/python -c 'import json; s=json.load(open("status.json")); assert not s["ok"] and s["api"]=="not_checked"'
    uv pip uninstall --offline --python "$root/smoke/bin/python" aegis-management
    test ! -e bin/aegis
    echo "PASS isolated wheel, headless release URL and uninstall" ;;
  frontend)
    cd frontend
    node --test ../scripts/ci-browser.test.cjs
    npm run typecheck
    npm run lint
    npm test
    npm run build
    cp ../scripts/f1/api.config.ts ../scripts/f6/preview.config.ts .
    cp ../scripts/f1/*.spec.ts tests/e2e/
    node ../scripts/ci-browser.cjs mock-api api.config.ts
    cp ../scripts/f6/review.spec.ts tests/e2e/demo/
    VITE_DEMO_MODE=true npm run build -- --outDir demo-dist
    node ../scripts/ci-browser.cjs demo preview.config.ts ;;
  ws-delivery)
    cd frontend
    E2E_LIVE_URL=http://127.0.0.1:4173 node ../scripts/ci-browser.cjs ws-delivery playwright.config.ts ;;
  integration)
    verify --integration
    verify --b6 ;;
  *) exit 2 ;;
esac
echo "PASS P5 $1"
