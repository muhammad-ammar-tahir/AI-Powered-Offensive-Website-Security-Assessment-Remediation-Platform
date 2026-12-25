# L6 disposable native Linux drill · v1.2

Use one fresh disk per OS and attempt. This is a test of amd64 Kali,
Debian, Ubuntu (DEB) and Fedora (RPM). It never authorizes a reboot or
package change on the workstation. A platform administrator must control
the disposable guest console. Treat Docker access there as privileged.
Keep this drill separate from production machines and release trust.

## Build inputs

[YOU RUN] On the isolated build runner from the AEGIS checkout root
(`/home/ammar/Desktop/AI-Powered Offensive Website Security Assessment`
in this workspace), follow [packaging](packaging.md) for locked tools
and supply the reviewed L4 artifacts and SHA256SUMS in dist/l4-0.2.0.
Use new output paths on every run. RPM additionally requires rpm,
rpmbuild, rpm2cpio and cpio. Run only the applicable bundle command.

```sh
cli/.venv/bin/python scripts/test_l6_vm.py
bash scripts/verify-linux-upgrade.sh --bundle deb dist/l6-deb-run01
bash scripts/verify-linux-upgrade.sh --bundle rpm dist/l6-rpm-run01
```

Expect eight guard tests and a PASS for each built pair. Each bundle
contains a pair directory with previous 0.2.0-1 and fixture 0.2.1-1,
a manifest and test signature. The builder discards the private signing
key. Deliver the public release.pem independently with its pinned digest.
Record both package digests and the source revision plus working changes.
Never promote the fixture version or its key.

## Prepare each trusted raw template

Use BIOS, virtio disk, systemd, a serial login on ttyS0 and a dedicated
ordinary test account. Require a unique machine ID, no existing AEGIS
installation, empty Docker containers and volumes, local Docker Engine
with Compose v2 on the default socket, free loopback port 8765 and free
disk for builds, backup and recovery. Preinstall native dependencies
including distro-provided Python 3.14, OpenSSL, Node 24, uv and Chromium
libraries. A missing package dependency blocks that OS. Keep normal package
manager checks enabled. No shared folders, host sockets or network devices.

* Place a sanitized copy of the matching source under /opt/aegis-l6/source.
  Prepare the ordinary account's CLI environment there with
  `uv sync --locked --offline` from /opt/aegis-l6/source/cli and
  `npm ci --offline --no-audit --no-fund` from /opt/aegis-l6/source/frontend.
  Include the matching Playwright Chromium cache. Leave the venv off PATH.
* Provision the verified pair read-only under /opt/aegis-l6/pair (root-owned
  0755 directory and 0644 files). Put the separately verified public pin in
  the test account's ~/.config/aegis/release.pem with mode 0600.
* Preload the pinned local python:3.14-slim, postgres:16 and redis:7-alpine
  images and the Docker build cache for both extracted package runtimes.
  Using the same builder and trusted dependency mirror during preparation,
  run `docker build -f Dockerfile.release --target database .` and
  `docker build -f Dockerfile.release --target runtime .` from each extracted
  usr/lib/aegis directory. Record image IDs. The native CLI builds normally.
  A cache miss in the disconnected guest is a blocker. Never reconnect it.
* Shut down and pin the raw image SHA-256 through the template owner.
  Record the distribution release, image digest and QEMU version per run.

[YOU RUN] From the same checkout root on an approved QEMU runner, set
OS to kali, debian, ubuntu or fedora and PIN to that template's trusted
64-digit lowercase SHA-256. Use a new output directory per attempt.

```sh
bash scripts/l6-guest.sh "/srv/l6/$OS.raw" "$PIN" "dist/$OS-run01"
```

Expect a checksum OK and a private serial guest console. The launcher
copies the raw disk before opening it, permits KVM or software emulation
and keeps that copy across in-guest reboot. Keep the console private.

## Guest only

[YOU RUN] Inside the new disposable VM, the guest administrator creates
a fresh /etc/aegis-l6-disposable regular file containing one random UUID
from /proc/sys/kernel/random/uuid, owned by root with mode 0644. Never
mark the shared runner. From /opt/aegis-l6/source as the ordinary user,
generate a test-only recovery key once and check the clean machine.

```sh
umask 077
python3.14 -c 'import pathlib,secrets; (pathlib.Path.home()/".aegis-l6-key").open("xb").write(secrets.token_bytes(32))'
cli/.venv/bin/python scripts/l6_vm.py clean
```

Continue only after each PASS. All checkpoints run as the same ordinary
user from /opt/aegis-l6/source, including after reboot. Use
`cli/.venv/bin/python scripts/l6_vm.py PHASE` with the phase below.
For native operations the guest administrator works from /opt/aegis-l6/pair
using the matching column. Review each transaction and decline unexpected
changes. No dependency overrides, purge, automatic privilege changes or
reboots are performed by the harness.

| Guest action before checkpoint | Debian family | Fedora | PHASE and expected result |
| --- | --- | --- | --- |
| Install previous | `apt-get --no-download install ./previous.deb` | `dnf --cacheonly install ./previous.rpm` | populate · init twice, ready, login, import one observation, generate technical report, compare browser and CLI downloads, stop |
| Authorized guest OS reboot from guest console | Wait for fresh login | Wait for fresh login | rebooted · same guest, changed boot ID, manual start, identical records and files, signed stage and encrypted backup |
| Upgrade while staged | `apt-get --no-download install ./candidate.deb` | `dnf --cacheonly install ./candidate.rpm` | upgraded · activate, healthy with same schema and records, preview removal and stop |
| Remove package only | `apt-get --no-download remove aegis-local` | `dnf --cacheonly remove aegis-local` | removed · package and CLI absent, settings, backup and owned database volume retained |
| Reinstall candidate | `apt-get --no-download install ./candidate.deb` | `dnf --cacheonly install ./candidate.rpm` | reinstalled · login and repeat data comparison, stop, next checkpoint done |

Use head@example.invalid and a unique generated password on the private
init prompts. Re-enter it for each browser check. The earlier package
predates L5 so the isolated source CLI stages the pair. The installed
candidate activates it. The test checks manual recovery after a clean
stop and reboot, not automatic startup, crash recovery or schema migration.

Copy only the six phase-named JSON summaries under ~/.aegis-l6 to the
private test record along with the base image digest and native transaction
results. Verify equal continuity hashes from populate through reinstalled.
Never export state.json, keys, backups, disks or console transcripts.
On failure record the phase and sanitized error, keep L6 open and restart
on a fresh disk after correction. Power off the guest and retire its private
copy according to lab policy. Never reuse the disk as a clean template.
