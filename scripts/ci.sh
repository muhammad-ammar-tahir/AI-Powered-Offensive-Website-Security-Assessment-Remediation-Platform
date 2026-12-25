#!/usr/bin/env bash
# One disposable copy per job. Run sequentially locally because service ports are fixed.
set -euo pipefail
cd "$(dirname "$0")/.."
jobs=(frontend backend ws-delivery integration cli migrations reports packages)
if [[ ${1:-} == all ]]; then
  for job in "${jobs[@]}"; do bash scripts/ci.sh "$job" "${2:-}"; done
  exit 0
fi
[[ " ${jobs[*]} " == *" ${1:?expected CI job} "* ]] || exit 2
[[ -z ${2:-} || $2 == --cached ]] || exit 2
work=$(mktemp -d /tmp/aegis-ci-XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
git ls-files -co --exclude-standard -z -- backend cli frontend scripts firewall docs \
  .env.example compose*.yaml Dockerfile.release* .github CONTRIBUTING.md |
  tar --null --no-recursion -T - -cf - | tar -C "$work" -xf -
echo "P5 $1"
env -i PATH="$PATH" HOME="$HOME" LANG=C.UTF-8 CI=true NO_COLOR=1 APP_ENV=test \
  XDG_DATA_HOME="$work/local" XDG_CONFIG_HOME="$work/config" npm_config_userconfig=/dev/null \
  bash "$work/scripts/ci-job.sh" "$1" "${2:-}" "$PWD"
