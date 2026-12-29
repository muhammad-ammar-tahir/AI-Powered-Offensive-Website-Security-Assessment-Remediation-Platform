# Local backup and recovery

## Protected recovery material

Use a trusted release checkout and a private Linux account. Keep a dedicated
32-byte random binary key on a separate protected volume. Use an approved
secret store to provision it as a single-link regular file owned by the
operator, mode 0400 or 0600. Never reuse an application, installation or
provider key. Escrow a second protected copy separately from the archive.
Losing this key makes recovery impossible. Retain previous keys until their
archives are retired. Do not put keys, sessions or connection settings in
arguments, logs, tickets or Git. Only filenames appear in the commands.

The encrypted database includes account password hashes, audit history and
project data. Protect archives and recovery directories accordingly. Retain
the original release settings, installation key and protected configuration
separately. Re-provision AI credentials only through an authorized workflow.
The release keeps external providers and network testing disabled.

## Operator workflow

Use the trusted checkout root with the installed CLI and `AEGIS_ROOT` set to
that root. Replace the example paths with existing private directories. The
key and archive must be regular, owner-only files. Symlinks, parent traversal
and overwriting a destination are rejected.

```sh
aegis backup /private/backups/release.aegis --key-file /protected/keys/recovery
aegis restore /private/backups/release.aegis --key-file /protected/keys/recovery --dry-run
aegis restore /private/backups/release.aegis --key-file /protected/keys/recovery
```

Backup targets the compiled release. It uses the local Compose management
socket and the existing head session supplied on stdin or at a hidden prompt.
It runs a fixed command inside the API container. Key and token are passed
in memory on stdin. No HTTP backup download or socket mount is added.
Record the returned archive SHA-256 separately and compare before recovery.

Restore requires the matching trusted checkout, its locked Python 3.14
`backend/.venv`, and local PostgreSQL server and client tools. Select the
PostgreSQL 16 tool directory first in PATH. Run as an ordinary user. No
running API, Docker daemon, release credentials or source database is required.

1. Dry-run authenticates the archive, checks schema revision, table set,
   structure, evidence allowlist, counts and checksums without starting a
   database. It does not exercise database constraints.
2. The default drill creates a fresh cluster under a generated private
   directory in /tmp. It initializes the P2 schema from the local migrations,
   inserts data in dependency order, compares counts and hashes, checks
   evidence links and verifies the audit chain. It stops and removes the copy.
3. Add `--keep` instead of `--dry-run` to retain a successful restore.
   The result includes the stopped data directory. This temporary directory
   can disappear on reboot. Treat its contents as plaintext. Keep the parent
   directory mode 0700. Local socket authentication trusts users who can
   enter this directory. TCP is disabled. Never expose this cluster.
4. Before any separately authorized cutover, reconcile newer deletions and
   expired evidence, verify the audit checkpoint and review role assignments.
   Have the database owner use the [release storage procedure](audit-retention.md)
   on a new secured destination. Do not promote the temporary credentials,
   resume jobs, copy Redis queues or replace a live volume. Remove the
   stopped recovery copy after review according to local retention policy.

If integrity, revision or space checks fail, preserve the original and its
trusted checksum, verify the key and checkout, and retry with sufficient
space or another known-good archive. Never rewrite the manifest to force
compatibility. After an interrupted restore, inspect only the generated
recovery directory and confirm PostgreSQL has stopped before cleanup.

## Version 1 contract

The binary envelope begins with `AEGIS-P3-1` and a NUL byte. That header
is authenticated as associated data. A 12-byte random nonce precedes the
AES-256-GCM ciphertext and tag. The encrypted JSON contains a manifest and
rows. The manifest records version 1, Alembic revision, redaction version,
configuration tables, evidence table, exclusions, report policy and
per-table row counts and SHA-256 digests. Each digest covers the primary-key
ordered array serialized with sorted keys and compact separators. The
archive contains no SQL, filenames to extract or executable instructions.

One read-only repeatable-read snapshot includes database records, project
configuration, redacted observations and report references. Expired or
deleted evidence payloads are cleared on capture. Original evidence IDs and
expiry metadata remain. Reports restore as reference_only without artifact
bytes or frozen input. Regenerate from retained observations where appropriate.
Sessions, provider configurations, raw scan artifacts, legacy finding evidence,
scan events, environment files and Redis state are excluded. The source
records maintenance.backup_created after capture, before delivery. This event
cannot prove a successful file write. Verify the returned checksum.

Version 1 supports small installations up to 16 MiB encrypted. The CLI checks
for 24 MiB free at the destination and 256 MiB free under /tmp for a drill.
These are preflight thresholds. Concurrent writers and PostgreSQL index or
WAL overhead can still exhaust space. A retained restore is a review copy.
Automatic live recovery and cross-revision conversion are unsupported.

## Local readiness

Head-only GET `/api/v1/admin/readiness` returns no-store local aggregates.
The existing `/ready` probe is unchanged. Queue lag is the oldest unexpired
queued report's age since its last update in seconds. Failed reports count
unexpired export requests. Cleanup backlog counts pending obligations.
A lag over 120 seconds, any failed report or pending cleanup, or less than
64 MiB or 10 percent free on the API temporary filesystem indicates degraded
status. The database size is reported in bytes. Temporary filesystem pressure
does not measure free space on the PostgreSQL volume. These are application
indicators, not direct broker latency measurements. A collection failure
returns 503 with unavailable status. No telemetry leaves the installation.

From backend, `.venv/bin/python -m scripts.verify_backup` runs the disposable
drill with the installed sibling CLI environment. It replaces Compose dispatch
with a local subprocess and exercises the real producer, CLI and PostgreSQL.

### Checking persistence and handing off source

The synthetic drill requires both locked Python environments and PostgreSQL
server tools on PATH. Run with assertions enabled. The CLI drill discards its
destination. A second empty PostgreSQL cluster loads the same validated rows
through the recovery loader, restarts on a private Unix socket and checks all
table digests, project and profile fields, audit rows and chain integrity again.
Compare against the capture point. The backup receipt is written afterward
and stays on the source. Neither destination is an installation to promote.

Keep source review separate from disaster recovery. From the checkout root
with the reviewed Git objects available, run the following in a private shell.

```sh
python3 -B scripts/test_source_handoff.py
work=$(mktemp -d) && python3 -B scripts/source_handoff.py "$work/source.zip"
```

The [review manifest](handoff/15a1e08.manifest.json) is the exact allowlist.
Verify the revision and archive SHA-256 against a trusted copy of the manifest.
The builder reads Git blobs directly, checks regular file modes, paths and
per-file hashes, then creates a new file exclusively. It never repacks a
development archive. The manifest provides checksums, not a signature.
Review the file list and content again before changing the pin. Pattern
checks cannot identify every possible secret. This historical source subset
omits the development seeder, local changes, installation data and generated
evidence. Use it for review only. Do not install from it or share a backup,
key, development archive or local environment alongside it.
