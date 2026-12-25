# Linux compatibility matrix v1.2 · AEGIS 0.2.0 · 2026-12-25

**No supported combination yet.** The native path requires one clean disposable
VM to complete every step below. Passing a subset does not grant support.
Results apply to the recorded build only. Preserve this matrix when adding
future release rows.

Source base 4b495bd plus working-tree changes through L5 and L6 test changes.
The older L4 amd64 DEB is aegis-local 0.2.0-1, SHA-256
`5773a52f871ec4a13caefd7e9c36f7edf12d6a82f1a919d4811885d4906c24f4`.
It predates the L5 updater. The freshly built source wheel also reports
0.2.0. Do not infer that either artifact upgrades the other.

## amd64

| OS and release | Runner | Runtime measured | Scope and evidence | Full path |
| --- | --- | --- | --- | --- |
| Kali Rolling 2026.3 | Shared VMware guest, kernel 7.1.5+kali-amd64 | System Python 3.14.8, Uvicorn 0.56.0, dpkg 1.23.11 | PASS A, B, C and D. See E and F for alternate-root package and populated upgrade checks. Guest reboot outstanding | UNVERIFIED |
| Debian 13 trixie | Container only, cached python:3.14-slim image 4b302a36e2e5 on Kali | Python 3.14.11, Uvicorn 0.56.0, dpkg 1.22.22 | PASS A repeated. No system install or reboot | UNVERIFIED |
| Ubuntu, release unmeasured | No runner | Unmeasured | DEB path untested | UNTESTED |
| Fedora, release unmeasured | No runner | Unmeasured | RPM path untested | UNTESTED |
| Linux Mint, release unmeasured | No runner | Unmeasured | DEB path untested | UNTESTED |
| Parrot, release unmeasured | No runner | Unmeasured | DEB path untested | UNTESTED |
| Rocky Linux, release unmeasured | No runner | Unmeasured | RPM path untested | UNTESTED |
| Arch Linux, release unmeasured | No runner | Unmeasured | No native Arch package or verified alternative installation | UNTESTED |

## arm64

All eight distributions are **UNTESTED** on arm64. No release or runtime
was measured. The current native packaging target is amd64. Require separate
artifacts and native arm64 runners before adding results.

## Reproduce the evidence

Run each command from the trusted checkout root. Use generated test data
and disposable storage. No system package installation or reboot is part
of these checks. The local checks require the cached tools described in
[packaging](packaging.md) and [developer setup](dev-setup.md).

### A. Packaged userspace

```bash
(cd dist/l4-0.2.0 && sha256sum -c SHA256SUMS)
bash scripts/verify-deb.sh dist/l4-0.2.0/aegis-local_0.2.0-1_amd64.deb local
bash scripts/verify-deb.sh dist/l4-0.2.0/aegis-local_0.2.0-1_amd64.deb container
```

The first smoke uses a private dpkg root on the current Debian-family
runner. The second runs offline without host mounts. Both unpacked the DEB,
discovered aegis 0.2.0, observed uninitialized doctor exit 2, checked the
first-head helper and removed the package while retaining a user marker.
Neither configured system dependencies. The container's Python comes from
/usr/local. No existing installation, configuration or volumes were used.

[linux-smoke.py](../scripts/linux-smoke.py) uses the package files in the
layout of the release Dockerfile. On both systems the headless dashboard
URL reached an ephemeral 127.0.0.1 port, dashboard and health returned 200
and an unknown API route returned JSON 404. The package parser produced
one synthetic observation. An independent mixed snapshot produced HTML,
PDF, JSON and SARIF in memory with two groups and three records. No database
or queue was connected. See C for a separate persisted workflow.

### B. CLI and synthetic updates on Kali

```bash
bash scripts/ci.sh cli --cached
```

Python 3.14.10 and uv 0.13.13. Ruff passed. All 87 CLI tests passed with
zero skips. The clean environment installed and removed the new wheel and
verified the headless default URL http://127.0.0.1:8765/dashboard as text.
The 15 [update tests](../cli/tests/test_updates.py) include alternate-root
dpkg transactions using signed synthetic 0.2.0 and 0.2.1 packages, recovery
from interruption and rollback after simulated readiness failure. Service
operations were mocked. This suite uses small DEB fixtures. Check E exercises the complete package files.

### C. Persisted offline workflow on Kali

```bash
(cd backend && DOCKER_HOST=unix:///var/run/docker.sock .venv/bin/python -m scripts.verify_test --r5)
```

Docker 28.5.2+dfsg4, Compose 2.40.3-3, PostgreSQL 16 Alpine, Redis 7 Alpine,
Python 3.14.10, Node 24.22.2, Playwright 1.65.2 and installed Chromium
159.0.8154.6. The source production build, local API readiness, database
migration, authenticated Redis checks and teardown passed. Fourteen
configuration tests, one Chromium journey and seven private report tests
passed with zero skips and two warnings. [The journey](../scripts/b6/reports.ts)
imported synthetic Trivy batches and checked project denial and byte-identical
browser and CLI PDF and JSON exports. This was a separate disposable stack.

### D. Full release recreation on Kali

```bash
bash scripts/verify-release.sh --installed
```

In v1 the frontend build passed with 601 locked dependencies. The database
image build stalled. The interrupted run reported startup failure and
successful disposable teardown. The cached overlay now supplies the local
Python context for both images with build networking disabled. Rendered
Compose assertions and frontend lint and formatting passed. The first
retry was blocked before execution by unavailable workspace approval credits.

**v1.1 retry passed on 2026-12-25.** The cached build matched 601 installed
dependencies and completed both images. The Chromium 159.0.8154.6 journey
passed on loopback port 33555 with generated accounts, non-root services,
CSRF denial, two synthetic sources, CLI and browser agreement, WebSocket
delivery and hard reload. The local provider was a mock. Forced recreation
retained sessions, PostgreSQL and Redis data, reviewed history and import
identity. The test checked key recovery, evidence deletion, logout and
redacted diagnostics. The process exited 0 with successful teardown.
This check exercised service recreation on the Kali VM. The guest OS did
not reboot.

### E. Signed DEB transaction on Kali

```bash
bash scripts/verify-linux-upgrade.sh
```

**PASS in a non-root alternate dpkg root.** The test uses a private package
database with the installed status and file lists of the host prerequisites
Python 3.14.8-1 and libc6 2.43-7. It uses the host interpreter. It does not
test obtaining these dependencies on a clean guest. The initial trial
omitted their file lists and emitted dpkg warnings. The corrected repeat
included both lists and completed without those warnings.

[The upgrade drill](../scripts/verify-linux-upgrade.sh) built the working
source as a temporary 0.2.1-1 candidate, including 47 dashboard files
(1,759,702 bytes). Its SHA-256 was
`eff63f33ea6674a85d53a8ee330a631c04b5fc0e74fa92f1b57c4e579c139463`.
Only the disposable copy carried this version. It is not a published release.
The drill used a temporary OpenSSL test key to sign the pair manifest.
The CLI verifier checked the signature, package identities and digests.
The test then configured 0.2.0-1, upgraded to 0.2.1-1, previewed removal,
removed, reinstalled and removed again. Installed runtime fingerprints,
CLI versions and headless URLs matched. A user marker survived. The
upgraded runtime passed the loopback, parser and four export checks from A.
Package files, test keys and temporary state were discarded.

The native transaction and the live service recreation were separate tests.
The drill did not activate an upgrade against a running installation with
an existing database or verify protected restore across that change.

### v1.1 verification summary

On 2026-12-25 checks A through E exited 0 on their listed runners. The
three L4 checksums matched. Repeated B passed 87 CLI tests in 12.31 seconds.
Repeated C passed 14 guard tests in 1.31 seconds, one Chromium journey and
seven report tests in 13.39 seconds with two warnings. No tests skipped in
these suites. D passed one additional Chromium journey. Both disposable
Compose projects reported successful teardown.

The runner inventory still contained the shared Kali guest and the cached
Debian container. No separate rebootable guest, KVM device, local VM tool
or matching cached Ubuntu or RPM-family image was available. Do not combine
the separate test paths into a platform support claim.

## Required VM acceptance record

The platform owner should add one row per exact release, architecture,
runtime, package digest and previous signed version. Keep a sanitized test
log with counts, exit statuses and separate results for these steps.

1. On a disposable clean boot, resolve package dependencies normally, install
   the native package, run preflight and initialize a generated head. Verify
   repeated init preserves identity, settings and volumes.
2. Start the local core. Check doctor, ready status, the loopback-only
   dashboard, headless CLI and login. Import a synthetic local fixture,
   record its ID and compare authorized GUI and CLI PDF and JSON exports.
3. Reboot the disposable guest with explicit authorization. Confirm a new
   boot ID and recover the same installation using the documented startup
   policy. Verify retained accounts, data, report references and readiness.
4. Follow [verified updates](updates.md) with two distinct signed native
   builds and protected backup. Recheck data, authorization and health.
5. Preview removal, stop services and uninstall via the native manager.
   Verify executable removal and retained configuration and data. Reinstall
   and confirm the same project and report remain accessible.

A failed or missing step blocks support for that row. Keep container results
separate. Never reboot the operator's system as a compatibility test.

### F. Populated package drill and guest checkpoints · 2026-12-25

[YOU RUN] From the checkout root on the prepared Kali build runner with
local Docker and the cached dependencies from A through E, run

```sh
cli/.venv/bin/python scripts/test_l6_vm.py
bash scripts/verify-linux-upgrade.sh --populated
```

Expect eight guard tests and four Chromium checkpoints followed by
disposable Compose teardown and final alternate-root removal. See the
[VM procedure](linux-vm.md) for native transactions and guest reboot.

**PASS for the alternate-root drill.** Kali 2026.3 amd64, system Python
3.14.8, Docker 28.5.2, Compose 2.40.3, Chromium 159.0.8154.6. The DEB
bundle signature verified and both SHA-256 digests matched the previous
and candidate values above. The candidate is a synthetic version bump.
A temporary dpkg root and a fresh Compose project used the packaged
dependencies via an offline build context. The harness supplied generated
head credentials to bootstrap. The source CLI staged the encrypted backup
and its activation routine checked readiness at schema c32bb1a980dc.
The native CLI performed doctor, status and export checks.

One synthetic head, project, import batch, finding and technical report
retained their IDs. Private PDF and JSON exports matched byte for byte
in Chromium and the CLI at population, service restart, upgrade and
reinstall. This extends E to a populated database without schema changes.
It does not test OS reboot, a native guest root or disaster restore.

| amd64 guest | Package | Native installation | Reboot | Populated upgrade | Remove and reinstall |
| --- | --- | --- | --- | --- | --- |
| Kali | DEB | UNTESTED | UNTESTED | UNTESTED | UNTESTED |
| Debian | DEB | UNTESTED | UNTESTED | UNTESTED | UNTESTED |
| Ubuntu | DEB | UNTESTED | UNTESTED | UNTESTED | UNTESTED |
| Fedora | RPM | UNTESTED | UNTESTED | UNTESTED | UNTESTED |

No disposable VM release or guest runtime measured. Eight offline gate
tests passed with zero skips, including a fake QEMU command. No QEMU,
KVM device, other disposable guest or native RPM build tools were
available. The platform owner must supply trusted images and a runner.
All four native paths remain open.

## L7 candidate 01 · 2026-12-25

[Exact package checksums and input manifest](l7/README.md) apply only to
this unsigned build. The L4 and L6 fixture versions above are separate.

| amd64 environment | Candidate verification | Native support |
| --- | --- | --- |
| Kali 2026.3 VMware, Python 3.14.8, Uvicorn 0.56.0, Chromium 159.0.8154.6 | PASS temporary dpkg root, local Docker, synthetic triage, report, restart, retained data, removal | BLOCKED pending dedicated VM and reboot |
| Debian 13 container, Python 3.14.11, Uvicorn 0.56.0 | PASS unpack, expected uninitialized doctor denial, isolated loopback and four in-memory formats, removal | BLOCKED pending dedicated VM and reboot |
| Ubuntu and Fedora | No guest runtime measured. RPM unavailable | UNTESTED |
| Mint, Parrot, Rocky, Arch and all arm64 | No candidate runners | UNTESTED |

No configuration passed the full native lifecycle. Do not combine
container output, separate signed test pairs and host results into a pass.
