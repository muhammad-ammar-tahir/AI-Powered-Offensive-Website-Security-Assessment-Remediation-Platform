#!/bin/bash
# Trusted local L7 build only. No host package operations.
set -euo pipefail
cd "$(dirname "$0")/.."
test "$(id -u)" != 0
test "$(dpkg --print-architecture)" = amd64
out=$(realpath "${1:?expected trusted local candidate directory}")
(cd "$out" && sha256sum --check SHA256SUMS)
deb="$out/aegis-local_0.2.1-1_amd64.deb"
test "$(dpkg-deb -f "$deb" Package)" = aegis-local
test "$(dpkg-deb -f "$deb" Version)" = 0.2.1-1
work=$(mktemp -d /tmp/aegis-l6-XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
export XDG_CONFIG_HOME="$work/config" XDG_DATA_HOME="$work/data"
unset AEGIS_PORT AEGIS_ROOT DISPLAY WAYLAND_DISPLAY DPKG_ROOT DPKG_ADMINDIR PYTHONOPTIMIZE
mkdir -p "$work/data/aegis" "$work/root/var/lib/dpkg/info"
for dep in python3.14 libc6; do
  test "$(dpkg-query -W -f='${Status}' "$dep")" = 'install ok installed'
  name=$(dpkg-query -W -f='${binary:Package}' "$dep")
  cp "/var/lib/dpkg/info/$name.list" "$work/root/var/lib/dpkg/info/"
  dpkg-query -s "$dep" >> "$work/root/var/lib/dpkg/status"
  echo >> "$work/root/var/lib/dpkg/status"
done
package() { dpkg --log="$work/dpkg.log" --force-not-root --root="$work/root" "$@"; }
package --install "$deb"
test "$("$work/root/usr/bin/aegis" --version)" = 'aegis 0.2.1'
PYTHONPATH="$PWD/scripts" cli/.venv/bin/python -c 'import sys
from pathlib import Path
from l6_populated import drill
drill(Path(sys.argv[1]), candidate_only=True)' "$work"
package --remove aegis-local
test ! -e "$work/root/usr/bin/aegis"
echo 'PASS alternate-root candidate removal'
