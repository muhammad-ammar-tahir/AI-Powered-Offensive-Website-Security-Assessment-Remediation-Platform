# Operating AEGIS on Linux

Use this guide for an **authorized local installation**. For a source
checkout or a private test environment see [developer setup](dev-setup.md).
For an account-free walkthrough use the [offline example](../README.md#offline-demonstration).

Check the [Linux compatibility matrix](linux-compatibility.md) before planning an installation. Native upgrade and reboot acceptance remain open.

### Local candidate 01 · 2026-12-25

The unsigned 0.2.0-1 DEB was verified in a disposable amd64 package root.
No clean native VM installation is approved. From the trusted checkout
root with the reviewed artifacts and cached dependencies, the observed
test commands were

```bash
sha256sum --check --quiet docs/l7/inputs.sha256
(cd dist/l7-local-01 && sha256sum --check ../../docs/l7/SHA256SUMS)
bash scripts/verify-candidate.sh dist/l7-local-01
```

First verify the [committed candidate](l7/README.md#committed-candidate).
Expect matching checksums, initialized doctor and two browser checks
with the same reviewed finding and report after restart. The harness
installs into a temporary root, uses a new local Compose project and
removes both. See [candidate scope and recovery](l7/README.md) before
testing. The instructions below cover a trusted source installation.

## Locate the installation

Use the trusted checkout root containing `compose.release.yaml`, `Dockerfile.release`,
`cli/`, `backend/` and `frontend/`. The examples below all run **from that root**.
Use the absolute path to the installation you administer.
[Source CLI setup](../cli/README.md) explains how to put the current
command on PATH for a single shell.

## First run

Only for a new release. Use a private interactive terminal as the designated
operator, without sudo. A browser is optional. Prepare the CLI as linked
above and use the trusted checkout root. This path requires Linux x86_64 or
aarch64, Python 3.14, uv, a local Linux Docker daemon with Compose 2.20+
and local named volumes. The 2 GiB settings filesystem check is a minimum.
Check Docker image and volume space separately. Building can download
dependencies. Use a stable private data directory outside the checkout.

```bash
export AEGIS_ROOT="$PWD"
(cd backend && uv sync --locked)
aegis preflight
aegis init
```

Expect the distribution, architecture, free space and a preflight result.
On a fresh installation the CLI tests binding 127.0.0.1 port 8765. If busy,
choose a free port **before init** and repeat the same global flags on
every command, for example `aegis --release --port 9876 preflight`.
Init builds and starts only PostgreSQL. Enter a private head email address
and confirm a new password of at least 12 characters and at most 72 UTF-8
bytes. Both inputs are hidden. The head account and its audit entry commit
together. Keep the password in a password manager. Use release start below
to bring up the dashboard. On a headless machine use a trusted local session
or a separately secured tunnel. Keep the service bound to loopback.

Escrow the complete `$XDG_DATA_HOME/aegis/release` directory (default
`~/.local/share/aegis/release`) separately from backups. Keep both
`aegis` and `release` directories private (0700). The five generated keys
in `.env.release` are independent. The installation metadata binds the
original source path, port and unique Compose project. Keep the same
operator, XDG location and checkout. After interruption repeat init with
the original options. It can recognize a committed account without changing
its password. A completed run checks local metadata only. Use preflight
to check storage and doctor to check running services. Never use init as
a password reset. If storage, keys or metadata disappear, stop and recover
the matching directory and volumes from protected escrow. Do not remove
markers or rerun setup against a different data path.

## Existing releases

Managed releases use the directory above. Legacy releases use a private
`.env.release` in the checkout root and the original `aegis-release` project.
Use the same CLI and Docker Compose access for management. The operator
must own that single-link regular file with mode 0400 or 0600. The five
required settings and protected recovery steps are in
[credential rotation](rotation.md). Keep secrets out of terminal output.
Remove stale shell overrides of the same settings, including
`AEGIS_PORT` when using the default port. Ordinary browser users need only
the trusted local URL and their own account. Docker access is highly privileged.

```bash
export AEGIS_ROOT="$PWD"
aegis --version
aegis --help
aegis --release doctor
aegis --release status --json
```

Expect `aegis 0.2.1` and the [command list](../cli/README.md). Doctor validates
the release manifest and Docker access. A stopped backend can pass those checks
while reporting **Runtime policy unverified**. Status returns `services`, `api`,
`ok` and `error`. Exit 5 with `not_checked` is expected if the backend is absent.
If another stack owns the port, stop here and ask its operator to resolve it.

## Start and use the compiled dashboard

Only the designated operator should start or stop shared services. Start can
rebuild images, download dependencies and initialize fresh storage. Confirm
the intended volumes and matching schema first. Never use a new empty database
as recovery for a missing account. Legacy installations require separate account provisioning. There is no default password or release seed command.

```bash
aegis --release start
aegis --release status --json
aegis --release doctor
aegis --release dashboard
```

Look for all three services running, `api` equal to `ready`, `ok` true and
**Runtime policy confirmed**. Dashboard prints
[http://127.0.0.1:8765/dashboard](http://127.0.0.1:8765/dashboard) and attempts
to open it in a graphical session. It does not check readiness. A headless
operator can copy this URL into a browser **on the same machine**. Use numeric
loopback. Do not publish the port on a LAN. An anonymous visit leads to
`/login`. Sign out from the user menu after review. See [authentication](api-auth.md)
if sign-in fails or the session expires.

The release serves `/api/v1` and `/api/v1/ws/scans/{job_id}` on this origin.
The latter reads existing job activity. Data services have no published ports.
For a preconfigured alternate port insert `--port 9876` after `--release` on
every command, or use the same `AEGIS_PORT` throughout. Changing ports
requires recreating the binding with the intended installation settings.
The example dashboard address then ends in `:9876/dashboard`.

## Review a saved document

1. Sign in and open **Findings**. Choose an authorized project. Use a dedicated
   synthetic project. Ask its owner for access if it is missing.
2. Under **Import a local report**, select **JSON** and a local UTF-8 file
   containing the [S1 example](report-import.md#s1-fixture-json). Maximum
   size is 64 KiB. No archives, source URLs, commands or raw customer data.
3. Choose **Preview report**. Check the project, source, warnings and omissions
   before **Import report**. Preview alone does not save a batch. A partial
   batch cannot demonstrate resolution. Synthetic results stay outside real
   risk metrics.
4. Review the group and its individual evidence references. **Compare batches**
   compares stored evidence only. Completing a remediation task still needs
   separate issue review.
5. In **Reports**, select the project, choose executive or technical and
   generate a private report. Wait for ready before downloading. Artifacts
   expire after 24 hours. Protect downloaded copies independently. See
   [exports](report-exports.md) for coverage limits and formats.

## Who can do what?

| Identity | Allowed work |
| --- | --- |
| Unauthenticated | Sign in and view public health or capability responses. No project access. |
| Unrelated developer | Cannot read another project's findings, history or downloads. A missing list entry or 403 is expected. |
| Project member | Read project evidence, import, request reports and update assigned work subject to server checks. |
| Project owner | Also assign to members, review status and perform authorized evidence deletion. |
| Head | Cross-project access, privileged project changes, audit verification, administrative readiness and protected backup. Provider credentials are per owner. Release provider calls remain disabled. |
| Database operator | Separate authorized migration and recovery responsibilities. A head account does not confer database ownership. |

The API checks current access for the CLI too. Never share accounts or session
tokens. A 401 requires a valid session. For 403 check membership, role or
disabled capability before retrying. Do not bypass denials with a different
project ID. Use the [CLI reference](../cli/README.md) for read and export limits.

## Diagnose and recover

Check [command selection](../cli/README.md#check-command-selection) first.
The source CLI uses an absolute `AEGIS_ROOT` before the user config file,
then the editable checkout. Changing directories alone does not select
an installation. Development uses `compose.infrastructure.yaml` with
`compose.backend.yaml` and a separate dashboard on port 5173. Release
uses `compose.release.yaml` on port 8765 by default. For a managed custom
port, replace `PORT` in diagnostic hints with the original port. An explicit
`--port` overrides `AEGIS_PORT`. Keep the same operator and checkout.

Doctor checks Compose and local Docker socket access. A stopped release
can pass doctor with runtime policy unverified. Status exits 5 and returns
`not_checked` when the backend is stopped, avoiding a probe of another
application on the same port. Dashboard prints the selected URL without
checking readiness. Check doctor and status before relying on that URL.
Neither check starts services or deletes volumes.

| Symptom | Safe action |
| --- | --- |
| Exit 2 or unexpected manifest | Check checkout path, selected mode, port, file owner and permissions. Restore trusted files from escrow. Never regenerate settings for existing data. |
| Docker unavailable | Have the operator check local daemon access. Do not elevate privileges or expose the Docker socket to containers. |
| Status degraded | `/health` checks API liveness. `/ready` checks database and Redis. A head can inspect `/api/v1/admin/readiness` for queue lag, failed reports, cleanup backlog and temporary storage pressure. A ready API alone does not prove delivery. |
| Missing or delayed report | Check expiry, project access, storage and worker health. Retry an unconfirmed request using the UI retry action. Avoid repeated submissions. |
| Schema or audit failure | Stop writes. Preserve the database, archives and trusted checkpoint. Have the database owner investigate using [audit recovery](audit-retention.md). Never stamp a missing revision or rewrite history. |

Share only the version, failing step, exit code and redacted status. Never
attach environment files, full Compose output, raw evidence, cookies or keys.

## Shutdown, backup and updates

For planned downtime, coordinate with users, stop new writes and let pending
reports finish. Before upgrading, use a head session for a
[protected backup and disposable restore](backup-recovery.md) while the
backend is running. Protect the separate recovery key and compare checksums,
row counts, evidence links and audit continuity. A dry run cannot prove a
database restore. Preserve settings and installation keys separately.

From the checkout root, the following command stops the three core services
and retains their volumes. It interrupts other users.

```bash
aegis --release stop
```

For managed native packages follow [verified updates and removal](updates.md)
before shutting down. Keep the data services online for staging and rollback.
There is no automatic update or live restore command. Review the release,
[risks](P6_REVIEW.md), lockfiles and migration path with the administrator.
Keep the previous build and backup. Have the migration owner apply reviewed
upgrades before restarting. Repeat status, doctor, sign-in and audit checks.
On failure preserve both copies and use a separately approved recovery plan.
Never point an older binary at an incompatible schema or delete volumes.
Use the [rotation runbook](rotation.md) for credential changes.
