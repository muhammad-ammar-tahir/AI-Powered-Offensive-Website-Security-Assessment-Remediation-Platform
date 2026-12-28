#!/usr/bin/env bash
# Offline guide smoke. No release daemon operations or user environment files.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
work=$(mktemp -d /tmp/aegis-guide-XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
git ls-files -co --exclude-standard -z -- backend cli docs scripts README.md CONTRIBUTING.md \
  compose.release.yaml compose.infrastructure.yaml compose.backend.yaml Dockerfile.release \
  frontend/tests/report-preview.mjs frontend/package*.json frontend/src frontend/.env.example .env.example |
  tar --null --no-recursion --exclude='.env' --exclude='.env.test' --exclude='.env.release' -T - -cf - |
  tar -C "$work" -xf -
cd "$work"
ln -s "$root/frontend/node_modules" frontend/node_modules
env -i HOME="$HOME" PATH="$PATH" UV_LINK_MODE=copy UV_OFFLINE=1 UV_PYTHON=3.14.10 \
  XDG_DATA_HOME="$work/local" XDG_CONFIG_HOME="$work/config" LANG=C.UTF-8 NO_COLOR=1 bash -eu -o pipefail <<'CHECK'
trap 'echo "Guide check failed at fixture line $LINENO" >&2' ERR
(cd cli && uv sync --locked)
export AEGIS_ROOT="$PWD"
export PATH="$AEGIS_ROOT/cli/.venv/bin:$PATH"
test "$(aegis --version)" = "aegis 0.2.1"
aegis --help >help.txt
for cmd in preflight init doctor start stop status dashboard findings reports backup restore; do
  grep -qw "$cmd" help.txt
  aegis "$cmd" --help >/dev/null
done
aegis --release findings list --help | grep -- '--offset' >/dev/null
aegis --release findings show --help | grep -F '{finding}' >/dev/null
aegis --release reports list --help | grep -- '--limit' >/dev/null
aegis --release reports export --help | grep -- '--output' >/dev/null
aegis backup --help | grep -- '--key-file' >/dev/null
aegis restore --help | grep -- '--dry-run' >/dev/null
test "$(aegis --release dashboard)" = http://127.0.0.1:8765/dashboard
test "$(aegis --release --port 9876 dashboard)" = http://127.0.0.1:9876/dashboard
test "$(aegis dashboard)" = http://127.0.0.1:5173/dashboard
echo "PASS version, help and headless dashboard URLs"
# Use real Compose rendering with synthetic settings. Only ps is stubbed.
REAL_DOCKER=$(command -v docker)
export REAL_DOCKER
mkdir stub
cat >stub/docker <<'STUB'
#!/usr/bin/env bash
set -eu
case ${8:-} in
  config|version) exec "$REAL_DOCKER" "$@" ;;
  ps) echo '[]' ;;
  *) exit 2 ;;
esac
STUB
chmod 700 stub/docker
cli/.venv/bin/python - <<'PY'
import os, secrets
with os.fdopen(os.open(".env.release", os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600), "w") as f:
    for name in ("DB_ADMIN", "DB_PASSWORD", "REDIS_PASSWORD", "APP_KEY", "SERVICE_KEY"):
        f.write(f"AEGIS_{name}={secrets.token_hex(32)}\n")
PY
(
  export PATH="$PWD/stub:$PATH"
  aegis --release doctor
  code=0
  aegis --release status --json >status.json || code=$?
  test "$code" = 5
  cli/.venv/bin/python - <<'PY'
import json
from pathlib import Path
s=json.loads(Path("status.json").read_text())
assert not s["ok"] and s["api"]=="not_checked" and set(s["services"].values())=={"absent"}
print("PASS absent stack, status 5")
PY
)
(cd cli && unset AEGIS_ROOT && .venv/bin/python -m pytest -q --tb=no)
(
  cd backend
  uv sync --locked
  .venv/bin/python -m scripts.verify_test --preflight
  .venv/bin/python -m scripts.verify_test --b1 --preflight
  .venv/bin/python -m scripts.verify_test --o7 --preflight
  .venv/bin/python -m scripts.verify_test --s8
)
cli/.venv/bin/python - <<'PY'
import re
from pathlib import Path

files = ["README.md", "CONTRIBUTING.md", "cli/README.md", "docs/operator-guide.md",
         "docs/dev-setup.md", "docs/api-auth.md"]
count = 0
for name in files:
    doc = Path(name)
    for link in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
        if link.startswith("http://"):
            assert link in {"http://127.0.0.1:8765/dashboard", "http://127.0.0.1:5173/dashboard"}
        else:
            target, _, anchor = link.partition("#")
            path = doc.parent / target if target else doc
            assert path.is_file(), (name, target)
            if anchor:
                headings = re.findall("^#+ (.*)$", path.read_text(), re.M)
                assert anchor in [h.lower().replace(" ", "-") for h in headings], link
        count += 1
for path in (".env.example", "backend/.env.example", "frontend/.env.example",
             "backend/tests/test.env.example", "backend/tests/compose.test.yaml",
             "backend/scripts/seed_dev.py", "Dockerfile.release", "scripts/ci.sh"):
    assert Path(path).is_file(), path
print("PASS guide links and filenames", count)
PY
node frontend/tests/report-preview.mjs
CHECK
