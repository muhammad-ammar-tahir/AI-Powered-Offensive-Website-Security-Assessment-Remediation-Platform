#!/bin/bash
# Boot a fresh raw disk copy. The guest owns reboot and package transactions.
set -euo pipefail
umask 077
if [[ $# != 3 || $EUID == 0 || ! $2 =~ ^[a-f0-9]{64}$ || ! -f $1 || -e $3 || -L $3 ]]; then
  echo 'Requires non-root, trusted raw image, pinned SHA256 and NEW run directory' >&2
  exit 2
fi
command -v qemu-system-x86_64 >/dev/null
mkdir -m 700 -- "$3"
cp --reflink=auto --sparse=always -- "$1" "$3/guest.raw"
cd -- "$3"
printf '%s  guest.raw\n' "$2" | sha256sum --check -
printf '%s\n' "$2" > base.sha256
chmod 600 guest.raw
exec qemu-system-x86_64 -nodefaults -no-user-config -machine q35,accel=kvm:tcg \
  -m 6144 -smp 4 -display none -serial stdio -monitor none -nic none \
  -drive file=guest.raw,format=raw,if=virtio
