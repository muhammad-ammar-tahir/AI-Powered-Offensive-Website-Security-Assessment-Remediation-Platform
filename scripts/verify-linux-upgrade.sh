#!/bin/bash
# L6. Local DEB drill or guest fixture builder. Never use the host package root.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(id -u)" != 0
test "$(uname -m)" = x86_64
format=deb
case ${1:-} in
  --bundle)
    [[ $# == 3 && ( $2 == deb || $2 == rpm ) ]] || exit 2
    format=$2
    output=$(realpath -m "$3")
    test ! -e "$output" ;;
  --populated|"") test "$(dpkg --print-architecture)" = amd64 ;;
  *) exit 2 ;;
esac
source_root=$PWD
work=$(mktemp -d /tmp/aegis-l6-XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
export XDG_CONFIG_HOME="$work/config" XDG_DATA_HOME="$work/data"
unset AEGIS_PORT AEGIS_ROOT DISPLAY WAYLAND_DISPLAY DPKG_ROOT DPKG_ADMINDIR
mkdir -p "$work/src" "$work/root/var/lib/dpkg/info" "$work/pair"
(cd dist/l4-0.2.0 && sha256sum --check SHA256SUMS)
if [[ $format == deb ]]; then
  cp dist/l4-0.2.0/aegis-local_0.2.0-1_amd64.deb "$work/pair/previous.deb"
else
  cp dist/l4-0.2.0/aegis-local-0.2.0-1.x86_64.rpm "$work/pair/previous.rpm"
fi
# Build the current source under a fixture-only next version. Preserve original locks.
tar --exclude='.env*' --exclude='__pycache__' --exclude='*.pyc' -cf - \
  Dockerfile.release Dockerfile.release.dockerignore compose.release.yaml \
  backend/{app,migrations,src,README.md,pyproject.toml,uv.lock,alembic.ini,release-init.sql,grants.sql.inc,scripts} \
  cli/{src,pyproject.toml,uv.lock,README.md} docs/P6_RISKS.csv scripts/{package.py,check-installed.cjs} \
  frontend/{public,src,tests/mocks,index.html,package*.json,tsconfig*.json,vite.config.ts} \
  | tar -C "$work/src" -xf -
ln -s "$source_root/frontend/node_modules" "$work/src/frontend/node_modules"
cd "$work/src"
sed -i '0,/^version = "0.2.0"$/s//version = "0.2.1"/' cli/{pyproject.toml,uv.lock}
"$source_root/backend/.venv/bin/python" scripts/package.py "$format" --desktop --output "$work/new"
mv "$work/new/"*."$format" "$work/pair/candidate.$format"
cd "$work"
# Sign only the generated test pair. No persistent key, production trust or network.
"$source_root/cli/.venv/bin/python" "$source_root/scripts/l6_sign.py" "$format"
if [[ ${1:-} == --bundle ]]; then
  mkdir -m 700 "$output"
  cp -R verified "$output/pair"
  cp config/aegis/release.pem "$output/release.pem"
  echo "PASS fixture bundle only. Deliver the public pin independently."
  exit 0
fi
# Record only actual installed prerequisites. No fake providers or dependency overrides.
for dep in python3.14 libc6; do
  test "$(dpkg-query -W -f='${Status}' "$dep")" = 'install ok installed'
  name=$(dpkg-query -W -f='${binary:Package}' "$dep")
  cp "/var/lib/dpkg/info/$name.list" root/var/lib/dpkg/info/
  dpkg-query -s "$dep" >> root/var/lib/dpkg/status
  echo >> root/var/lib/dpkg/status
  dpkg-query -W -f='${Package} ${Version}\n' "$dep"
done
export PATH="$work/root/usr/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
package() { dpkg --log="$work/dpkg.log" --force-not-root --root="$work/root" "$@"; }
mkdir -p data/aegis
printf 'synthetic retention marker\n' >data/aegis/preserve
check() {
  test "$(dpkg-query --admindir="$work/root/var/lib/dpkg" -W -f='${Status} ${Version}' aegis-local)" = "install ok installed $1-1"
  test "$(command -v aegis)" = "$work/root/usr/bin/aegis"
  test "$(aegis --version)" = "aegis $1"
  test "$(aegis dashboard)" = "http://127.0.0.1:8765/dashboard"
  grep -Fxq 'synthetic retention marker' data/aegis/preserve
  "$source_root/cli/.venv/bin/python" - "$2" <<'PY'
import json,sys
from pathlib import Path
from aegis_cli.updates import fingerprint
assert fingerprint(Path("root/usr/lib/aegis"))==json.loads(Path("verified/release.json").read_bytes())["runtime"][sys.argv[1]]
PY
  echo "PASS configured $1, runtime fingerprint, headless CLI and marker"
}
package --install verified/previous.deb
check 0.2.0 previous
if [[ ${1:-} == --populated ]]; then
  "$source_root/cli/.venv/bin/python" "$source_root/scripts/l6_populated.py"
else
  package --install verified/candidate.deb
fi
check 0.2.1 candidate
aegis update status --help >/dev/null
# Repeat the packaged loopback, parser and export checks after upgrade.
base="$work/root/usr/lib/aegis"
mkdir runtime
cp -R "$base/backend/app" "$base/dashboard" runtime/
(cd runtime && "$base/backend/.venv/bin/python" -B -c "$(cat "$source_root/scripts/linux-smoke.py")" "$(cat "$source_root/docs/report-examples/mixed.json")")
aegis uninstall --preview | grep -F 'Preview only'
package --remove aegis-local
test ! -e root/usr/bin/aegis
test ! -e root/usr/lib/aegis
grep -Fxq 'synthetic retention marker' data/aegis/preserve
package --install verified/candidate.deb
check 0.2.1 candidate
package --remove aegis-local
test ! -e root/usr/bin/aegis
test ! -e root/usr/lib/aegis
grep -Fxq 'synthetic retention marker' data/aegis/preserve
echo 'PASS full DEB alternate-root upgrade, removal, reinstall and final removal'
