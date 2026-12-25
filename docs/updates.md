# Local updates and removal

## Scope and trust

This procedure covers managed amd64 native installations with an unchanged
PostgreSQL schema. The operating system package manager owns the CLI and
runtime. AEGIS never installs a package as root, downloads a release, runs
migration scripts or changes the database revision. Keep a trusted L5 CLI
available in a separate operator virtual environment for recovery across
package replacement. Older L4 artifacts lack these commands. For the
isolated CLI select the native runtime with AEGIS_ROOT=/usr/lib/aegis and
use the same operator, port and XDG directories as at initialization.

Use a reviewed pair of packages from one distribution, both built for the
same schema and safe to use against each other's stored data. The signer
must verify that compatibility, including application-level semantics.
A matching revision alone cannot establish it. Do not stage schema changes.
They need a separate migration owner, restore rehearsal and approval.

Provision the release authority's PEM public key independently at
`$XDG_CONFIG_HOME/aegis/release.pem` (default
`~/.config/aegis/release.pem`). Verify the fingerprint over an independent
trusted channel. Keep the parent directory private and the file single-link,
operator-owned, mode 0400 or 0600. Never accept a key supplied by a bundle.
Keep the signing key offline. The CLI uses OpenSSL SHA-256 detached signature
verification, with no online revocation service. On suspected compromise
suspend updates and replace the pin through the trusted channel. Old bundles
will no longer verify. No production signing key ships with the application.

## Bundle contract

The local bundle directory contains release.json, its binary detached
release.sig, previous.deb and candidate.deb (or both .rpm). Maximum 8 KiB
each for manifest and signature, 256 MiB per package. The signature covers
the exact manifest bytes. The test suite signs with a temporary RSA key
using OpenSSL dgst with SHA-256. The manifest has exactly these fields.

| Field | Meaning |
| --- | --- |
| format | deb or rpm |
| previous, candidate | Three numeric version components, strictly increasing. Native revision 1, package aegis-local. |
| schema | One shared 12-digit lowercase hexadecimal Alembic head |
| sha256 | Object with previous and candidate SHA-256 hashes of the complete package files |
| runtime | Object with previous and candidate SHA-256 fingerprints of each clean extracted usr/lib/aegis tree |

For each independently reviewed build use
`aegis_cli.updates.fingerprint` on the extracted runtime directory. In
sorted relative path order it hashes each UTF-8 POSIX path, a NUL byte and
the raw SHA-256 digest of file contents. Symlinks are rejected. File modes,
the launcher and the optional desktop entry remain under native package
manager control. Verify the complete package digest again at the privileged
handoff, using an administrator-controlled copy and trusted pin. Never let
a privileged installer follow mutable user-controlled files without checking
them. A signature does not protect against a compromised installation owner.

## Operator sequence

Run from `/usr/lib/aegis` as the designated operator. Examples assume the
default port and existing absolute paths. For another port use the original
global port option on every invocation. First suspend writes, let reports
finish and restrict access during maintenance. Keep PostgreSQL, Redis and
the old API running for staging. Escrow settings and keys separately and
follow the [backup drill](backup-recovery.md). Keep the 32-byte recovery
key outside the bundle and installation. Never enter credentials on the
command line.

```bash
aegis --release update status
aegis --release update stage /private/releases/pair --key-file /protected/keys/recovery
```

Expect the installed version and phase. Staging requires a current head
session at the private prompt. It checks the pinned signature, hashes,
native metadata, installed files, storage ownership and live revision,
then makes an encrypted snapshot and authenticates it with a dry run.
The [P3 exclusions](backup-recovery.md) still apply. The private update
directory is under the managed release data directory. It contains the
verified pair, before.aegis and a durable state file. Completed transactions
move to saved- directories on later staging. Protect and retain them under
your backup policy. Failed preparation publishes no candidate for installation.

After a successful stage, have the authorized package operator install
the verified candidate using the native manager. Avoid concurrent service
management. Keep both data services running. From the same directory run

```bash
aegis --release update activate --key-file /protected/keys/recovery
aegis --release status --json
```

Activation rechecks the pair, installed runtime, live schema and backup.
It rebuilds only the API and bundled GUI. Ensure approved build dependencies
and base images are available beforehand. Compose may require registry
access during a real rebuild. Success requires all core services running,
a ready loopback response and the disabled network-testing, scan-job and
external-AI capabilities. Expect healthy and an unchanged revision.
Check sign-in, retained records and audit continuity before resuming writes.

## Interruption and rollback

1. Run update status. If interrupted before publication, repeat staging.
   Preserve any private interrupted workspace until reconciliation.
   For staged or activating, resolve any incomplete native transaction,
   verify the selected version and repeat activation. Ordinary start refuses
   an unfinished transaction. If data services stopped, have their operator
   restart the original services against the same volumes first.
2. Failed readiness records failed and requests a backend-only stop. Check
   its actual status. Keep users out and preserve logs and the archive.
   Retry activation after repair or request rollback eligibility.
3. From `/usr/lib/aegis` run the following command.

```bash
aegis --release update rollback --key-file /protected/keys/recovery
```

While the candidate is installed, expect exit 4 directing the operator to
the verified previous package. Only on that specific result, have the
package operator reinstall that package. Run the same command again.
Expect rolled-back after health verification. No database restore or
automatic downgrade occurs. If validation fails, stop and preserve both
versions. For a changed schema or incompatible writes, involve the migration
owner and restore only to a new isolated destination for review.

## Removal and separate purge approval

From `/usr/lib/aegis` run `aegis uninstall --preview`. Bare uninstall
also only previews. After backup and a coordinated release stop, remove
aegis-local through the owning package manager. Leave XDG settings,
keys, backups, exports, service logs and named volumes intact. Reinstall
the verified matching version at the original path with the same user
and storage. Check status, doctor and sign-in before resuming use.
Do not rerun initialization to replace missing data.

Destructive purge is a separate manual retention operation. The CLI
rejects uninstall --purge. Require the data owner's explicit recorded
confirmation naming the installation ID, exact owned volumes, retained
backup, selected files and irreversible loss. Independently check ownership,
retention holds and restore viability. If any check or confirmation is
missing, preserve everything. Never use wildcard removal or global pruning.
