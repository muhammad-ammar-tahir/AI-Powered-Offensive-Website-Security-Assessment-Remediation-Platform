#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../../frontend"
work=$(mktemp -d /tmp/aegis-f1.XXXXXXXX)
echo "Disposable frontend: $work"
mkdir "$work/frontend"
{ git ls-files -z; git ls-files -z --others --exclude-standard -- 'src/*.test.ts' 'src/*.test.tsx'; } | tar --null -T - -cf - | tar -xf - -C "$work/frontend"
cd "$work/frontend"
unset E2E_LIVE_URL VITE_API_BASE_URL VITE_WS_URL VITE_DEMO_MODE
export CI=true NO_COLOR=1
node --version
npm --version
npm ci --no-fund --no-audit
status=0
gate() {
  local label=$1 rc=0
  shift
  "$@" >"../$label.log" 2>&1 || rc=$?
  printf '%s exit=%s\n' "$label" "$rc"
  if ((rc)); then status=1; fi
}
gate typecheck npm run typecheck
gate lint npm run lint -- --format json --output-file ../lint.json
gate unit npm test
gate build env VITE_DEMO_MODE=false VITE_API_BASE_URL=/api/v1 npm run build
for phase in typecheck build; do
  echo "$phase TS diagnostics: $(grep -Ec 'error TS[0-9]+:' "../$phase.log" || true)"
done
if [[ -f ../lint.json ]]; then
  node -e 'const files=require("../lint.json"); for(const k of ["errorCount","warningCount"]) console.log("ESLint",k,files.reduce((n,f)=>n+f[k],0))'
fi
grep -E 'Test Files |Tests  |Tests +[0-9]|Duration ' ../unit.log || true
grep -E 'transformed|dist/index.html|built in|error during build|chunks are larger' ../build.log || true
if [[ -d dist ]]; then du -sh dist; fi
if ((status)); then exit 1; fi
if [[ ${1:-} == --f6 ]]; then
  npm run test:e2e -- --project=demo --list
  gate demo npm run test:e2e -- --project=demo --workers=1 --reporter=list
  # Keep the production dist intact. Route interception disables browser caching,
  # so use the bundled demo for repeated direct navigation checks.
  gate preview-build env VITE_DEMO_MODE=true node_modules/.bin/vite build --outDir demo-dist
  cp "$here/../f6/preview.config.ts" .
  cp "$here/../f6/review.spec.ts" tests/e2e/demo/
  gate review npm run test:e2e -- --config=preview.config.ts --project=demo --workers=1 --reporter=list review.spec.ts
  grep -hE '^(chromium |[a-z]+ overflow px| +[0-9]+ (passed|failed|skipped))' ../demo.log ../review.log || true
  find dist -type f -printf '%s %p\n' | sort -rn
  exit "$status"
fi
gate demo npm run test:e2e -- --project=demo --workers=1 --reporter=list auth.spec.ts smoke.spec.ts
cp "$here"/api.config.ts .
cp "$here"/*.spec.ts tests/e2e/
gate mock-api npm run test:e2e -- --config=api.config.ts --workers=1 --reporter=list
for phase in demo mock-api; do
  echo "$phase"
  grep -E '([0-9]+ (passed|failed|skipped|did not run)|Test timeout of|Error: browserType.launch: Executable)' "../$phase.log" | cut -c1-110 || true
done
exit "$status"
