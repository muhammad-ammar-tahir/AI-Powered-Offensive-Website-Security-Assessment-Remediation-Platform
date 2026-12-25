#!/bin/bash
# L6 userspace smoke only. Never use the host package database.
set -euo pipefail
package=$(realpath "${1:?pass a locally built deb}")
cd "$(dirname "$0")/.."
case ${2:-container} in
  container)
    runner=(docker --host unix:///var/run/docker.sock run -i --rm --pull=never --network none
      --read-only --tmpfs /tmp:rw,exec,nosuid,nodev,size=512m --user 65534:65534
      --cap-drop ALL --security-opt=no-new-privileges python:3.14-slim) ;;
  local)
    runner=(env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LANG=C.UTF-8) ;;
  *) exit 2 ;;
esac
"${runner[@]}" sh -ec '
  test "$(id -u)" != 0
  test -f /etc/debian_version
  test "$(dpkg --print-architecture)" = amd64
  work=$(mktemp -d /tmp/aegis-deb-XXXXXXXX)
  trap "rm -rf -- $work" EXIT
  cd "$work"
  export HOME="$work" XDG_DATA_HOME="$work/data"
  mkdir -p data/aegis root/var/lib/dpkg
  touch data/aegis/preserve
  cat >aegis.deb
  test "$(dpkg-deb -f aegis.deb Package)" = aegis-local
  test "$(dpkg-deb -f aegis.deb Architecture)" = amd64
  package() { dpkg --log="$work/dpkg.log" --force-not-root --root="$work/root" "$@"; }
  package --unpack aegis.deb
  export PATH="$work/root/usr/bin:$PATH"
  test "$(command -v aegis)" = "$work/root/usr/bin/aegis"
  aegis --version
  test -s root/usr/lib/aegis/dashboard/index.html
  code=0
  aegis --release doctor || code=$?
  test "$code" = 2
  (cd root/usr/lib/aegis/backend && .venv/bin/python -B -m scripts.first_head --check)
  # Reproduce the native release Dockerfile layout without editing package files.
  base="$work/root/usr/lib/aegis"
  grep -Fxq "COPY backend/app ./app" "$base/Dockerfile.release"
  grep -Fxq "COPY dashboard ./dashboard" "$base/Dockerfile.release"
  mkdir runtime
  cp -R "$base/backend/app" "$base/dashboard" runtime/
  (cd runtime && "$base/backend/.venv/bin/python" -B -c "$1" "$2")
  package --remove aegis-local
  test ! -e root/usr/bin/aegis
  test ! -e root/usr/lib/aegis
  test -e data/aegis/preserve
  echo "PASS alternate-root unpack, uninitialized doctor, removal and preserved state"
' smoke "$(cat scripts/linux-smoke.py)" "$(cat docs/report-examples/mixed.json)" < "$package"
