#!/usr/bin/env bash
# Linux, local Docker Compose v2, uv, Node and Playwright Chromium.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
work=$(mktemp -d /tmp/aegis-release-XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
tar --exclude='__pycache__' --exclude='*.pyc' --exclude='.env*' -cf - \
  Dockerfile.release Dockerfile.release.dockerignore compose.release.yaml \
  scripts/release-cached.yaml backend/{app,migrations,src,README.md,pyproject.toml,uv.lock,alembic.ini,release-init.sql,grants.sql.inc} \
  cli/{src,pyproject.toml,uv.lock} frontend/{public,src,tests/mocks,tests/release.mjs,index.html,package*.json,tsconfig*.json,vite.config.ts} \
  | tar -C "$work" -xf -
cd "$work/cli"
uv sync --offline --no-dev --no-editable --frozen
cd "$work/frontend"
if [[ ${1:-} == --installed ]]; then
  cp -a "$root/frontend/node_modules" .
  node "$root/scripts/check-installed.cjs"
else
  npm ci --offline --no-fund --no-audit
fi
VITE_RELEASE=true VITE_WS_URL= VITE_API_BASE_URL=/api/v1 VITE_DEMO_MODE=false npm run build
mkdir -p ../dashboard/ui
mv dist ../dashboard/ui/
cd ../backend
UV_PROJECT_ENVIRONMENT="$work/packages/app/.venv" uv sync --offline --no-dev --no-editable --frozen
cd ..
args=(--cached)
if [[ ${2:-} == --measure-findings ]]; then args+=(--measure-findings); fi
node frontend/tests/release.mjs "${args[@]}"
