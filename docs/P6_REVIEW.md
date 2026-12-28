# P6 local defensive review

Reviewed 2026-12-25 by Codex on base `4b495bd` plus the current workspace changes.
This is an implementation review. Independent sign-off remains outstanding.
The [risk register](P6_RISKS.csv) records the reviewer, impact, control or fix,
test evidence and disposition for each item. Backend test paths there are relative
to `backend/tests` or its `unit` directory.

## Decision and scope

The local gate passed with 3 fixed, 7 controlled and 2 open medium risks.
No unresolved high or critical privacy or integrity finding was identified in
the reviewed paths. This decision applies to the default local release with
synthetic imports and external AI and network testing disabled.

An open high or critical risk blocks release. Record new risks in the CSV with
a unique P6 number, lowercase severity and one of these states.

- **open** means a gap still needs action.
- **fixed** means the defect was reproduced and the correction verified.
- **controlled** means an existing safeguard passed the cited checks.

`backend/scripts/verify_packages.py::check_risks` runs before the CI package
builds. It rejects missing baseline rows, incomplete or duplicate entries,
unknown classifications and open high or critical risks. Reviewers must
reopen an entry if its assumptions fail. CI cannot discover unrecorded risks,
authenticate the reviewer or prevent someone bypassing the workflow.
Require CI acceptance and independent approval before distributing any build.

## Trust assumptions and limits

- The checkout, Compose files and local Docker administrator are trusted.
  CLI validation checks the resolved service endpoints, build sources and
  privilege settings. A host administrator can change files or run Compose
  directly. The API still has a bridge interface. Loopback publication and
  mocked denial checks do not prove physical network isolation.
- Project access is evaluated against the active account, ownership or
  membership. Head users can read all projects and the audit log. Operators
  must protect audit identity fields, including addresses in historical rows.
  Cache controls cannot retract previously saved responses or downloads.
- Installation keys are separately protected on a trusted local filesystem.
  Losing a key can make credentials unrecoverable. Host compromise, process
  memory access and copies made before deletion are outside these controls.
  See [rotation](rotation.md) and [backup recovery](backup-recovery.md).
- The chain verifier detects discontinuities relative to stored history.
  A privileged administrator could replace history or restore an older valid
  copy. Keep an independently protected checkpoint and compare after restore.
  See [audit retention](audit-retention.md).
- Evidence tests cover approved synthetic parser variants. Metadata filtering
  cannot recognize every personal identifier or credential in a plausible
  package or rule name. Keep unsanitized customer data outside this boundary.
  AI fixtures use mock transports only. No provider retention, live endpoint
  or third-party model behavior was validated.

## Offline dependency inventory

The versioned lockfiles are the full inventories. Counts include development
and platform-specific entries. They are not installed runtime counts.
The review read lock records and digest fields locally without fetching
packages or consulting an advisory service.

| Inventory | Scope | Selected versions |
| --- | --- | --- |
| [Backend](../backend/uv.lock) | 89 registry packages plus the local package. All 89 carry SHA-256 artifact hashes | FastAPI 0.168.0, Starlette 1.10.0, Pydantic 2.14.4, SQLAlchemy 2.1.10, Alembic 1.20.1, Redis 8.2.0, Celery 5.7.0, cryptography 51.0.1, bcrypt 5.1.0, fpdf2 2.9.0 |
| [CLI](../cli/uv.lock) | 25 registry packages plus the local package. All 25 carry SHA-256 artifact hashes | HTTPX 0.29.0, Typer 0.29.5, Rich 15.0.0, platformdirs 4.16.0 |
| [Dashboard](../frontend/package-lock.json) | 638 non-root entries, 632 integrity fields. Six optional entries bundled in Tailwind oxide WASI lack individual integrity fields | React 19.3.1, Vite 8.4.1, TypeScript 6.0.3, Axios 1.22.0, Zod 4.6.7, Playwright 1.65.2, Vitest 5.1.2 |
| [Release build](../Dockerfile.release) and [services](../compose.release.yaml) | Image references remain mutable | node:24-slim, python:3.14-slim, postgres:16, redis:7-alpine, uv 0.13.13 |

Lock SHA-256 values, in backend, CLI and dashboard order, for comparison
with a future release candidate.

```text
bbc2a45f704d7da3346fff3e21da8ac151806f806264fb2a81d1e7b411fa38bb
8e84f933524443e9719141464f1f2adea0e6932e1f7ec42d86d7e771c3f811a4
7727c4b47a135d26973ea9e288937b0c126e94c6e96a2579d19b7fd8cb761c9c
```

## Independent review still required

1. Release engineering should verify source inclusion, immutable image digests,
   publisher provenance, bundled dependencies and installed package contents.
   Compare an offline advisory snapshot with the final dependency and OS inventory.
2. An independent application reviewer should repeat role removal, session
   revocation, evidence retention and export access checks across both interfaces.
   Review audit access and personal data retention with the privacy owner.
3. A database administrator should verify production grants, external checkpoints,
   restore custody, rotation and backup expiry on representative disposable copies.
4. A host reviewer should confirm actual listeners, rootless compatibility,
   outbound restrictions and platform isolation on a separately authorized host.
   Keep privileged services and network testing disabled.
5. Before any new external AI use, obtain a separate privacy review of data
   minimization, consent, provider retention and endpoint policy. Recheck CI
   enforcement and branch protection on the hosted repository.

For measured results and exclusions see [the P6 progress record](progress.md).

## N16 update · 2026-12-28 · local review by Codex

Base `15a1e08960baa7ca9aba5bc076949d29e85194f8` with working tree changes.
Both original medium risks remain open. Newly recorded high and critical
version matches block release. No exception, distribution approval or
change to the high/critical blocking policy was granted.

### P6-11 · Release engineering owns image verification

Public Docker Hub Official Images tag metadata and the corresponding
Docker Library repo-info records agreed on the following index and Linux
amd64 child manifest digests at review. Each value below is SHA-256.
The config ID is from repo-info. The [metadata commit](https://api.github.com/repos/docker-library/repo-info/git/commits/1ef50451a596195435273f162532bce414098690)
is dated 2026-12-28 08:56:18 UTC and GitHub reports it unsigned.
These observations alone cannot authenticate image publishers or build
attestations. Hub links track moving tags. Record links are revision-specific.

| Hub tag and source | Index | linux/amd64 manifest | Config ID |
|---|---|---|---|
| [node:24-slim](https://hub.docker.com/v2/repositories/library/node/tags/24-slim) · [record](https://github.com/docker-library/repo-info/blob/1ef50451a596195435273f162532bce414098690/repos/node/remote/24-slim.md) | `57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202` | `1e2a191da7ef812346099744c3eabe9206ad21fdde53e9c2f5d2eaa76aeb60e0` | `98f9bb5782a822b7a796239bc6f7d3d649566e92eaa07bdd0ba0abbd7539b634` |
| [python:3.14-slim](https://hub.docker.com/v2/repositories/library/python/tags/3.14-slim) · [record](https://github.com/docker-library/repo-info/blob/1ef50451a596195435273f162532bce414098690/repos/python/remote/3.14-slim.md) | `6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0` | `8548aabd3961a19911cca28aabb3791b9301a018a99af27e5105b49db1b15b12` | `a99c02734fa49f927511fed6a1a2783574127e7d4b58958e547cdf004a7f0bec` |
| [postgres:16](https://hub.docker.com/v2/repositories/library/postgres/tags/16) · [record](https://github.com/docker-library/repo-info/blob/1ef50451a596195435273f162532bce414098690/repos/postgres/remote/16.md) | `8c56a5f8982cf54400049fdfa1887ac6c3894f9a3c2e1c96646a69a7b9751084` | `73e58c1416f6a41db12def341b6ae0b2da6f279e7a8474c866ea7f81c5634986` | `ed7ec702e8139f8857382358c4cdd18602c4f57bfc30e03d7f53ddc1ca3fe4e5` |
| [redis:7-alpine](https://hub.docker.com/v2/repositories/library/redis/tags/7-alpine) · [record](https://github.com/docker-library/repo-info/blob/1ef50451a596195435273f162532bce414098690/repos/redis/remote/7-alpine.md) | `7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe` | `e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446` | `bb8953020f6597e47d5d699a9910a25d77a69608dbd58e0f722940598ed85fc0` |

Local Docker inspection returned Linux amd64 for all three cached images.
Redis matched the public index and config ID. The other cached references
differed as follows. No local child manifest descriptor was returned.

| Tag | Cached repository digest (SHA-256) | Cached config ID (SHA-256) |
|---|---|---|
| python:3.14-slim | `03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e` | `4b302a36e2e5f3702c265b97b32bcc45fe0647c759ea0805e0a9ae593403cb4f` |
| postgres:16 | `ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a` | `a026aff735540e5492c2ac4a782edd7dffa9b3b816dbda710d63b7a84f2c9b82` |

Node was absent locally. The offline harness supplies compiled frontend
and Python build inputs. It cannot validate a clean build from the four
public images. No conclusion about the cause of drift or other architectures.

#### Update procedure before distribution

1. For each release and security refresh, record the target OS/architecture,
   registry, official repository, tag, UTC timestamp and publisher identity.
   Re-read the index by digest, hash the exact bytes, select the matching
   platform descriptor and verify its manifest, config and layer hashes.
   Never substitute an image ID for a manifest digest.
2. Independently verify the publisher's signed provenance against the
   approved trust roots, expected builder, source revision and subject digest.
   Preserve verification output, tool version and reviewer decision with the
   candidate. Hold the change if proof is missing, ambiguous or mismatched.
3. Review the base OS package inventories and build inputs including uv
   0.13.13. After approval update all affected stages of Dockerfile.release
   and the Redis reference in compose.release.yaml together. Use the reviewed
   platform manifest for a single-platform build. Review every child before
   supporting additional platforms. Record the prior approved set for rollback.
4. Seed the approved offline cache separately. Repeat package validation,
   clean candidate build, disposable startup, migration and recovery checks
   and CI acceptance on that revision. Roll back only to compatible approved
   inputs, retaining data and configuration. Reopen on any digest drift.

### P6-12 · Independent dependency reviewer owns advisory disposition

All three file hashes still match the historical table above. From the
repository root with Python 3.14, reproduce the L7 inventory without
building packages, reading environment files or contacting a registry.

```bash
set -e
review=$(mktemp -d)
python3 scripts/l7_manifest.py --locks-only > "$review/dependencies.json"
cmp "$review/dependencies.json" docs/l7/dependencies.json
sha256sum "$review/dependencies.json" backend/uv.lock cli/uv.lock frontend/package-lock.json
```

Inventory SHA-256 `2f9bd211a873d128adbe0a5d581817e71c748d07ea39efbc963835b2520eadbc`.
The 754 records comprise 90 backend, 26 CLI and 638 npm entries.
There are 95 distinct registry name/version pairs across the Python locks
and 628 npm name/version pairs, including development and platform variants.
Use the last node_modules segment for nested npm paths, retaining scopes
and any explicit package name. Preserve all original paths for attribution.

The operator approved the GitHub Advisory Database and OSV on 2026-12-28.
See the [dated review and derived snapshot](security/advisories/2026-12-28/README.md)
for source IDs, checksums, matches, exceptions and limitations. This
supersedes the preliminary inventory-only decision. Version matches
require triage and do not establish runtime reachability. No exceptions
are approved. Distribution is blocked under the existing risk policy.

- The independent reviewer must verify source authenticity, range matching,
  alias disposition, runtime scope and the recorded exceptions or gaps.
- Release engineering must account separately for the two local packages,
  the six optional bundled Tailwind WASI entries without individual integrity
  fields, build tools, OS packages and installed artifacts. Recheck exposure
  against the actual distribution before making a runtime claim.
- For each match record identifier, affected component, impact, owner, fix
  or mitigation, evidence and review date. Any proposed exception needs a
  named approver, justification, expiry and retest trigger. An open high
  or critical item still blocks. Repeat on lock, image or advisory updates.

## N18 · 2026-12-28 · local test candidate

P6-13 and P6-14 are fixed for new builds from the revised backend lock.
The older snapshot and candidate 01 remain historical evidence. The
application uses bcrypt and opaque, server-side sessions in
`backend/app/core/security.py`. Source review found no JOSE imports.
With operator approval, removed python-jose and its orphaned ecdsa, rsa
and pyasn1 dependencies offline. All retained registry records compared
equal. A clean locked sync confirmed the four imports absent. The guarded
B3 run passed 14 configuration and 25 authentication/security tests.
The risk gate now requires all 15 rows. Missing new rows and open
high/critical risks are denied. See `test_release_secrets.py`.

P6-11 remains with release engineering for publisher and platform provenance.
P6-12 needs independent review of the revised inventory. P6-15 remains with
reporting. The text-only PDF renderer in `app/services/report_exports.py`
does not supply an image to FPDF, but the affected Pillow dependency remains
installed. Report regressions cannot establish dependency remediation.
No exceptions or distribution authorization. Rebuild old environments
from the new lock before relying on removal.
