# AEGIS local candidate 01 · 2026-12-25

**BLOCKED for release. No supported Linux configuration.** For isolated
evaluation with generated data only. The distribution and reboot gate in
[the support matrix](../linux-compatibility.md) remains open. No public
upload, release tag, production signature or installation on the host.

## Release notes

This build pairs the compiled React dashboard and FastAPI on numeric
loopback with PostgreSQL and Redis. The native package owns the CLI.
The wheel alone provides management commands and needs a separate runtime.
The release accepts project-authorized synthetic imports, review history,
remediation, local report generation and authorized downloads. Follow the
[format limits](../report-import.md) and [export policy](../report-exports.md).
Imports describe supplied observations only. Missing evidence and missing
coverage cannot establish that a site is secure.

Keep scanning, network testing, supervisor, firewall management and external
AI disabled. A mock provider test grants no permission to transmit evidence.
The deployment excludes scanner workers and privileged sidecars. Docker
access for the local operator remains highly privileged. Limit the browser
to the same machine.

## Candidate identity

[Manifest](manifest.json) records the Git base **plus** the fingerprint
of the [build inputs](inputs.sha256). The base commit by itself cannot
reconstruct this modified tree. Preserve the reviewed source separately.
The DEB and wheel in `dist/l7-local-01/` are identified by
[SHA256SUMS](SHA256SUMS). Digests detect changes relative to this trusted
record. They do not authenticate a publisher. The DEB shares the earlier
L4 version number. Do not use it as a signed upgrade or mix earlier
artifacts into this set.

[Inventory](dependencies.json) records sorted pairs of package name or
npm installation path and locked version, including development, optional
and platform-specific entries. This is a lock inventory. It does not
enumerate installed OS libraries or attest to vulnerability status.
The open P6 risks are mutable base images and dependency advisory coverage.
See [the review](../P6_REVIEW.md) for independent review requirements.

## Committed candidate

Commit `30bc398b404390a1c40f8cc3a26cb53b8502e376` captured the candidate
and verification records. The original manifest identifies the earlier
build base plus working changes. The original verifier compares its base
to the current HEAD, so it reports a manifest difference after commit.
Preserve that record. For this exact snapshot check the committed records,
the complete tracked tree outside the three updated guides, the listed
inputs and the local package bytes. Use a clean working tree. Stop if
any check fails or untracked build inputs are present.

## Local reproduction

[YOU RUN] From the trusted checkout root
`/home/ammar/Desktop/AI-Powered Offensive Website Security Assessment`
with the recorded local artifacts present, verify identity first. Stop on
any mismatch. Run only in a disposable test environment with the local
dependency caches and preloaded images described in the matrix.

```bash
test -z "$(git status --porcelain --untracked-files=all)"
git diff --quiet 30bc398b404390a1c40f8cc3a26cb53b8502e376 -- . ':!CONTRIBUTING.md' ':!docs/l7/README.md' ':!docs/operator-guide.md'
sha256sum --check --quiet docs/l7/inputs.sha256
(cd dist/l7-local-01 && sha256sum -c ../../docs/l7/SHA256SUMS)
bash scripts/verify-deb.sh dist/l7-local-01/aegis-local_0.2.0-1_amd64.deb local
bash scripts/verify-deb.sh dist/l7-local-01/aegis-local_0.2.0-1_amd64.deb container
bash scripts/verify-candidate.sh dist/l7-local-01
```

Expect silent Git and input checks and two OK package lines. The unpack checks
expect doctor exit 2 before initialization. The candidate journey requires
a successful initialized doctor, two matching Chromium sessions, disposable
teardown and alternate-root package removal. The harness supplies generated
head credentials and an offline dependency context. A simulated package
root cannot prove native installation, reboot or service auto-start.

To rebuild on a prepared amd64 runner, choose a **new** output directory.
The observed build command was
`backend/.venv/bin/python scripts/package.py deb --desktop --output dist/l7-local-01`.
Use [the guest procedure](../linux-vm.md) for platform testing. Its L6
version-bumped fixture exercises the update mechanism only. A real upgrade
requires two distinct reviewed, compatible versions and a trusted signature.

## Recovery and stop conditions

1. On a failed check, record the phase, exit code and package hashes.
   Stop dependent steps. Do not publish, replace a working installation,
   delete volumes or stamp a schema.
2. Preserve the matching private installation directory, volumes, protected
   archive and separately escrowed recovery key. Keep secrets and backups
   out of this candidate directory. Follow [backup recovery](../backup-recovery.md)
   to check the archive and restore to a new isolated destination. Verify
   audit continuity, record counts and references before considering cutover.
3. Follow [update recovery](../updates.md#interruption-and-rollback) only for
   a verified staged pair on the unchanged schema. This unsigned set is
   ineligible. Escalate incompatible schemas to the migration owner. For
   lost credentials follow [rotation](../rotation.md). Never recreate a
   missing administrator by seeding a release.

## Verification record

All checks refer to the build inputs above. The record distinguishes
the exact artifacts, the source build, and isolated configuration checks.
Repeated subsets overlap and must not be added together.

- The DEB (53,456,838 bytes) and wheel (21,926 bytes) rebuilt byte for
  byte on the same runner. Package inspection covered 47 dashboard files
  (1,759,702 bytes). All 282 recorded inputs verified. Altering a copy
  of the input list failed verification. A separate offline installation
  of this wheel printed 0.2.0, passed headless URL and help checks, refused
  an absent installation with exit 2 and uninstalled successfully.
- In the exact DEB journey, the CLI passed doctor and ready status.
  Chromium 159.0.8154.6 signed in on loopback. Its authenticated API client
  created a project and imported one synthetic Gitleaks observation. A
  CSRF-protected explicit review changed open to accepted risk with a
  one-hour expiry. A technical report reached ready. The CLI and browser
  downloaded identical PDF and JSON files. A fresh login after Compose
  stop/start found the same head, project, batch, finding, single review,
  audit ID, report and export digests. This used the API for triage.
  Both temporary stack and package were removed.
- The first terminal interruption left no usable verdict for the pending
  runs. The two abandoned test projects were identified by exact Compose
  labels, temporary roots and creation times and removed. Only completed
  retries count. A wheel test with a new empty dependency cache could not
  resolve dependencies offline. The locked retry used the existing cache.

### Additional isolated checks

[YOU RUN] From the same trusted checkout root with the local caches,
Playwright Chromium, private PostgreSQL test tooling and Docker available,
run the following sequentially. Expect exit 0 and no unexpected skips.
Wait for guarded loopback ports 55432 and 56379 to be free between jobs.
Never stop a listener to make room.

```bash
bash scripts/verify-release.sh --installed
bash scripts/verify-operator.sh
cli/.venv/bin/python scripts/test_l6_vm.py
(cd backend && .venv/bin/python -m scripts.verify_test --s8)
(cd backend && .venv/bin/python -m scripts.verify_audit_release)
(cd backend && .venv/bin/python -m scripts.verify_first_head)
(cd backend && .venv/bin/python -m scripts.verify_backup)
```

The restore verified 12 records and 17 checksums in 2.988 seconds.
Report references survive backup but artifact bytes do not. Sessions,
provider credentials and installation keys require separate handling.

### Gate evidence by phase

| Phase | Result and boundary |
| --- | --- |
| O8 | Local application PASS. One B6 Chromium journey checked the pipeline badge, completion and cleanup, dashboard exclusion, head visibility and unrelated developer denial across API restart. Two WebSocket tests passed. Real firewall and worker bridge checks excluded. |
| S8 | PASS. 167 offline importer tests. Synthetic documents only. |
| D5 | PASS. Compiled browser check verified two sources, reviewed history, redaction, dashboard exclusion, CLI agreement and persistence. |
| A5 | Mock PASS. Offline settings, consent refusal, quota error, human review, developer access, withdrawal and stale evidence passed with a loopback stub. External AI stays off. |
| R5 | PASS. One Chromium journey and seven tests (two warnings) verified assignment, comparison, retry, private AI-off PDF/JSON equality, 403/404 and dashboard totals. |
| P1 | Local PASS. Release checks enforced non-root core, dropped capabilities, no privileged mounts, loopback publication and internal data services. No host isolation certification. |
| P2 | PASS. Ten event tests (two warnings), separate audit restart and restore, seven denied writes on each database, safe first-discontinuity diagnostic. |
| P3 | PASS. Disposable backup, dry run, restored checksums, denied developer, corrupt and incompatible archives, local diagnostics and low-space checks. |
| P4 | PASS. 46 secret, authentication, proxy and upload checks plus one outage denial and one recovered login. |
| P5 | PASS locally. All eight jobs returned 0. See CI detail below. Hosted checks pending. |
| P6 | Local risk gate PASS twice during packaging. Three fixed, seven controlled, two medium open. Independent sign-off pending. |
| P7 | PASS. Guide test checked 49 links and filenames, headless URL, absent stack, six readiness checks, offline imports, 320px Chromium layout and tagged PDF with zero requests. |
| L3 | Partial. Generated head retained its identity and password hash through two retries with one valid audit event. Private native interactive setup remains unverified. |
| L4 | Partial. Rebuilt and tested wheel and amd64 DEB. No matching RPM build or guest verification. |
| L5 | Partial. CLI suite covers staged update and rollback guards using test material. No distinct signed native upgrade pair for this exact version. |
| L6 | BLOCKED. Eight guard tests passed. No dedicated VM installation, reboot, populated upgrade and removal sequence on any distribution. |

### CI detail

The recorded jobs were integration, backend, migrations, reports, cli,
ws-delivery, frontend and packages. Additional scoped runs from backend
used `.venv/bin/python -m scripts.verify_test` with one of `--r5`, `--p4`
or `--p2` at a time. All returned 0.

Local jobs ran in disposable source copies using `bash scripts/ci.sh JOB --cached`
from the checkout root. Backend lint and type checks passed across 151
type-checked files. The backend ran 557 unit tests, integration ran 36
top-level tests (nine warnings) and two health checks. Separate configuration
guards passed 14 tests per invocation. Four migration checks passed. Report
validation passed 12 tests (three warnings) and inspected 16 PDF pages
covering 96 group IDs and references. The CLI ran 87 tests. Frontend
typecheck, lint, builds, 57 tests across 13 Vitest files and Playwright
mock-api (23), demo (5) and ws-delivery (2) passed. The B6 journey is
listed above. No unexpected skips reported. Host-dependent suites remain
outside this local gate. Hosted CI was not run.
