#!/bin/bash
# Inspect only locally built, trusted outputs. No host package database or daemon writes.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
artifacts=$(realpath "${1:?pass the package output directory}")
comparison=${2:+$(realpath "$2")}
work=$(mktemp -d /tmp/aegis-inspect-XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
export XDG_DATA_HOME="$work/data" XDG_CONFIG_HOME="$work/config" UV_OFFLINE=1
unset AEGIS_ROOT AEGIS_PORT DISPLAY WAYLAND_DISPLAY
version=$("$root/cli/.venv/bin/python" -c 'import tomllib,sys; print(tomllib.load(open(sys.argv[1],"rb"))["project"]["version"])' "$root/cli/pyproject.toml")
deb=$artifacts/aegis-local_${version}-1_amd64.deb
rpm=$artifacts/aegis-local-$version-1.x86_64.rpm
wheel=$artifacts/aegis_management-$version-py3-none-any.whl
mkdir rpm database
test "$(dpkg-deb -f "$deb" Package)" = aegis-local
test "$(dpkg-deb -f "$deb" Version)" = "$version-1"
test "$(dpkg-deb -f "$deb" Architecture)" = amd64
test "$(rpm --dbpath "$work/database" -qp --queryformat '%{NAME} %{VERSION}-%{RELEASE} %{ARCH}' "$rpm")" = "aegis-local $version-1 x86_64"
dpkg-deb -f "$deb" Depends | grep -F python3.14
rpm --dbpath "$work/database" -qp --requires "$rpm" | grep -Fx python3.14
test -z "$(rpm --dbpath "$work/database" -qp --scripts "$rpm")"
dpkg-deb -e "$deb" control
test "$(ls control)" = control
dpkg-deb -x "$deb" deb
(cd rpm && rpm2cpio "$rpm" | cpio -id --no-absolute-filenames --quiet)
diff -qr deb/usr rpm/usr
# Independent regression check against the archives, including the CLI wheel.
"$root/cli/.venv/bin/python" - "$wheel" <<'PY'
import re, sys
from pathlib import Path
from zipfile import ZipFile
forbidden = re.compile(r'(^|/)(\.env[^/]*|\.git[^/]*|__pycache__|node_modules|\..*?cache|uploads|evidence|seed_dev.py)(/|$)|\.(pyc|db|sqlite3?|log)$')
with ZipFile(sys.argv[1]) as package:
    assert "aegis_cli/__init__.py" in package.namelist()
    assert not any(forbidden.search(n) for n in package.namelist())
for p in Path("deb").rglob("*"):
    assert not forbidden.search(str(p)), p
    if p.is_file():
        assert str(p).startswith("deb/usr/lib/aegis/") or str(p) in (
            "deb/usr/bin/aegis", "deb/usr/share/applications/aegis.desktop")
assert not Path("deb/usr/lib/aegis/frontend/src").exists()
PY
test -z "$(find deb/usr rpm/usr -type l -print -quit)"
echo "PASS matching native payloads, $(find deb/usr -type f | wc -l) files"
(cd "$root/cli" && UV_PROJECT_ENVIRONMENT="$work/wheel" uv sync --locked --no-dev --no-install-project --offline --quiet)
uv pip install --offline --python wheel/bin/python --no-deps "$wheel"
for dir in wheel deb/usr rpm/usr; do
  (
    export PATH="$work/$dir/bin:$PATH"
    test "$(command -v aegis)" = "$work/$dir/bin/aegis"
    test "$(aegis --version)" = "aegis $version"
    aegis --help >/dev/null
    code=0
    aegis --release doctor >doctor.txt 2>&1 || code=$?
    test "$code" = 2
    grep -q 'Release requires' doctor.txt
    if [[ $dir != wheel ]]; then
      base="$work/$dir/lib/aegis"
      test -s "$base/dashboard/index.html"
      test -s "$base/dashboard/favicon.svg"
      test -n "$(find "$base/dashboard/assets" -name '*.js' -print -quit)"
      (cd "$base/backend" && .venv/bin/python -B -m scripts.first_head --check)
      grep -q '^COPY dashboard ./dashboard$' "$base/Dockerfile.release"
      echo "PASS $dir assets and first-head imports"
    fi
    echo "PASS $dir discovery, version, help and uninitialized doctor exit 2"
  )
done
uv pip uninstall --python wheel/bin/python aegis-management
test ! -e wheel/bin/aegis
echo 'PASS isolated wheel removal'
# Reuse setup's own private format with fresh credentials and no installed services.
export REAL_DOCKER
REAL_DOCKER=$(command -v docker)
mkdir stub
cat >stub/docker <<'STUB'
#!/bin/bash
set -eu
case ${10:-} in
  config|version) exec "$REAL_DOCKER" "$@" ;;
  ps) echo '[]' ;;
  *) exit 2 ;;
esac
STUB
chmod 700 stub/docker
for dir in deb rpm; do
  export XDG_DATA_HOME="$work/$dir-data"
  base="$work/$dir/usr/lib/aegis"
  "$root/cli/.venv/bin/python" - "$base" <<'PY'
import json, os, sys
from pathlib import Path
from aegis_cli.initialize import destination, prepare, write
os.umask(0o077)
home=destination()
home.mkdir(parents=True)
prepare(home,Path(sys.argv[1]),8765)
write(home/"initialized",json.loads((home/"installation.json").read_text())["id"])
PY
  PATH="$work/stub:$PATH" "$work/$dir/usr/bin/aegis" doctor | grep -F 'core Compose configuration and local Docker access OK.'
done
echo 'PASS release doctor with real manifest rendering and an empty fake process list'
if [[ -n ${2:-} ]]; then
  for file in "$wheel" "$deb" "$rpm"; do
    cmp "$file" "$comparison/${file##*/}"
  done
  echo 'PASS byte-identical wheel, DEB and RPM'
fi
