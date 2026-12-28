# AEGIS CLI 0.2.1

For the operational sequence, see the [operator guide](../docs/operator-guide.md).
These source-checkout instructions are separate from [native compatibility results](../docs/linux-compatibility.md). There is no published package
installation command in this guide.

## Prepare the current CLI

Use Python 3.14 and uv 0.13.13. From the trusted checkout root in a clean
development copy, run the following in one Bash session. The subshell keeps
the parent in the root. Sync creates or updates only the CLI virtual environment.
It requires the locked packages locally or access to their registry.

```bash
(cd cli && uv sync --locked)
export AEGIS_ROOT="$PWD"
export PATH="$AEGIS_ROOT/cli/.venv/bin:$PATH"
aegis --version
aegis --help
```

Expect `aegis 0.2.1`. For a persistent checkout selection, put
`root = "/absolute/path/to/AEGIS"` in `$XDG_CONFIG_HOME/aegis/config.toml`
(default `~/.config/aegis/config.toml`). The absolute `AEGIS_ROOT` takes
precedence. Editable installs can fall back to their source checkout. Wheels
need explicit configuration. Never trust a directory solely because it is
the current directory.

## Check command selection

From the trusted source root, inspect resolution locally before running a
launcher. Keep paths and shell definitions private.

```bash
type -a aegis
command -v aegis
./cli/.venv/bin/aegis --version
./cli/.venv/bin/aegis --help
```

If the selected command is trusted, compare `aegis --version` and
`aegis --help` with those results. An old executable or shell alias can
hide new flags. Run the explicit checkout launcher to bypass aliases and
stale command caches. A matching version alone cannot identify a checkout.
Doctor reports its version, mode and manifest names and warns when PATH
selects a different file from the checkout launcher. It never executes
the other launcher. Shell aliases and functions are visible to the shell
only. The native package launcher selects its packaged root and adds
`--release` automatically.

## Shipped commands

Run from the root with the CLI on PATH. Global flags precede the command.
Use `--release` for the compiled installation. Omitting it selects development
for core management and project reads. `--port` or `AEGIS_PORT` requires
`--release` and accepts 1024–65535. Backup always uses release services.
Restore uses the local backend environment.

| Command or argument pattern | Result |
| --- | --- |
| `preflight` | Check fresh release requirements without starting any services. |
| `init` | Set up private release settings and one initial head. Requires an interactive terminal on first run. |
| `update status` / `update stage` / `update activate` / `update rollback` | [Verified native package handoff](../docs/updates.md) for managed installations. |
| `uninstall [--preview]` | Read-only removal preview. Persistent state stays with the operator. |
| `doctor` | Checks trusted paths, resolved Compose policy and local daemon access. On a running release also checks capabilities. |
| `status [--json]` | Reports PostgreSQL, Redis, backend and API readiness. Skips probing unless the selected backend is running. |
| `dashboard` | Prints the URL and uses xdg-open in a graphical session. It does not start or validate a server. |
| `start` / `stop` | Builds and starts the three core services or stops them with volumes retained. There is no development Vite server in this command. |
| `findings list PROJECT` / `findings show PROJECT FINDING` | Reads a project page or one redacted observation as JSON. |
| `reports list PROJECT` | Lists unexpired reports as JSON. Use a ready ID from the same project for export. |
| `reports export PROJECT REPORT --format pdf --output PATH` | Saves a new private file. Formats are pdf, json, html and sarif. Existing paths are refused. |
| `backup OUTPUT --key-file PATH` | Head-only encrypted backup to a new file. Requires the local management socket. |
| `restore ARCHIVE --key-file PATH --dry-run` | Checks archive integrity and compatibility. Omitting the flag runs a disposable restore drill. |

Uppercase arguments denote your own UUIDs or private paths. List commands
accept `--offset` (default 0) and `--limit` (default 50, range 1–100).
For example, in the same root shell, inspect the exact argument order safely.

```bash
aegis --release findings list --help
aegis --release findings show --help
aegis --release reports list --help
aegis --release reports export --help
aegis backup --help
aegis restore --help
```

Project reads, exports and backup need an existing session from an approved
local workflow. Supply it only through the hidden prompt or protected stdin.
The CLI has no interactive sign-in, stored session or automatic refresh.
Do not paste tokens into shell arguments. If no approved session handoff
exists, use the browser for project work. Both clients require current API
authorization. See [authentication](../docs/api-auth.md).

Management uses the local Docker socket at `/var/run/docker.sock`. Remote
contexts and profile overrides are ignored. See [protected recovery](../docs/backup-recovery.md)
before using backup or restore. The separate key is exactly 32 binary bytes.
The optional `--keep` retains a stopped plaintext recovery copy. Never combine
it with `--dry-run`.

## Exit status

Zero means the command completed. A successful launch request alone does
not prove readiness. Exit 2 indicates usage or unsafe configuration. For
management, 3 indicates Docker availability, 4 a Compose failure or timeout,
5 readiness or policy failure and 6 a browser opener error. For project reads
and exports, 3 indicates session, access or expiry, 4 a request or response
problem and 5 a local export write failure. Backup and restore report generic
failures with 4. Backup can also return 5 for low space.

## Planned installation and unavailable commands

There is no CLI command for subsequent account creation, login, direct imports, report
generation, live scanning, automatic updating or restoring over a live database.
Use the GUI for supported imports and report generation. L6 installation
instructions are pending verification of the actual distribution. No installer
syntax is promised for that milestone.

## First run

Follow [first run and recovery](../docs/operator-guide.md#first-run) after
preparing the CLI. Both setup commands select release mode. For a different
port use the same global flags on every invocation, for example
`aegis --release --port 9876 preflight` and `aegis --release --port 9876 init`.
Existing checkout-local `.env.release` installations retain their original
Compose project. Setup refuses to adopt or overwrite those installations.
