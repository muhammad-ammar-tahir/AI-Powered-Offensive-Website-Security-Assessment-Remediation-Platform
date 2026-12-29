#!/usr/bin/env bash
# Offline production build in a private copy. Don't read developer .env files.
set -euo pipefail
cd "$(dirname "$0")/../.."
work=$(mktemp -d /tmp/aegis-initial-XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
cp -R frontend/{src,public,tests/mocks,index.html,package*.json,tsconfig*.json,vite.config.ts} scripts/f6/measure-initial.mjs "$work/"
mkdir "$work/tests"
mv "$work/mocks" "$work/tests/"
cp -a frontend/node_modules "$work/"
root=$PWD
cd "$work"
node "$root/scripts/check-installed.cjs"
env -i PATH="$PATH" HOME="$HOME" LANG=C.UTF-8 CI=true VITE_RELEASE=true VITE_DEMO_MODE=false \
  VITE_API_BASE_URL=/api/v1 VITE_WS_URL= bash -ec 'node_modules/.bin/tsc -b && node measure-initial.mjs'
