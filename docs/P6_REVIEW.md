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
