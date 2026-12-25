# Local packages for amd64

These unsigned artifacts are for local verification. Distribution, signing,
license review and the final installation procedure remain pending. The
maintainer address and LicenseRef-AEGIS are internal build placeholders.

## Build from the trusted checkout root

Use Linux x86_64, Python 3.14.10, uv 0.13.13, Node 24.22.2 and locked
dependencies already available in the uv cache and frontend/node_modules.
Prepare the CLI and backend virtual environments as in the developer guide.
The native tools used for this build were dpkg-deb 1.23.11, RPM 6.1.0,
rpm2cpio and cpio. Put the desired tools on PATH. Allow at least 2 GiB
of temporary space per build. No Docker daemon is needed to build.

```bash
backend/.venv/bin/python scripts/package.py all --desktop --output dist/check-a
backend/.venv/bin/python scripts/package.py all --desktop --output dist/check-b
bash scripts/verify-native.sh dist/check-a dist/check-b
bash scripts/verify-deb.sh dist/check-a/aegis-local_0.2.0-1_amd64.deb
```

Use new output directories. Existing artifacts are never replaced. The
individual targets are `wheel`, `deb` and `rpm`. Each native target also
outputs its CLI wheel. Omit `--desktop` for headless distributions. Version
comes from cli/pyproject.toml, with native revision 1. Use the same source,
toolchain, dependency caches, flags and SOURCE_DATE_EPOCH (default 1704067200)
to compare releases. Each build prints SHA-256 values.

Expect identical native file trees and byte-for-byte agreement across
rebuilds. The verifier uses a private RPM database, installs the wheel into
a temporary environment and tests both extracted launchers. It requires
Docker Compose for offline rendering, with an empty service list substituted.
The last command uses an already cached python:3.14-slim Debian image, no
network, no bind mounts and a non-root, temporary dpkg root. It tests unpack
and removal. The image's Python is installed under /usr/local, outside dpkg.
Full package-manager dependency resolution and configuration still need
a distribution providing python3.14. Do not override dependency checks.
Use an independent matching RPM-family system for native RPM transactions.

## Ownership and lifecycle

- The native package `aegis-local` alone owns /usr/bin/aegis. Use one
  package manager per installation. Keep standalone wheels confined to
  isolated environments with the existing trusted checkout configuration.
- Native commands select release mode and /usr/lib/aegis as the trusted
  runtime root. This directory holds CLI and backend dependencies, backend
  application and migrations, first-run and recovery helpers, release
  Compose and image recipes, locks and the built dashboard. The private
  backend/.venv/bin/python file is a generated interpreter wrapper.
  No developer environment is copied. The desktop option also owns
  /usr/share/applications/aegis.desktop and opens the default release URL.
  For other ports use the CLI with the original port.
- No installer hooks, systemd units, automatic service starts, image pulls
  or account creation run on package install. Local service management
  requires Docker with Compose v2. Explicit first run and start may need
  build dependencies and base images. See [first run](operator-guide.md#first-run).
  A source installation is bound to its original location. Do not point
  it at the packaged runtime or silently reinitialize it.
- The operator owns private settings under XDG_DATA_HOME/aegis/release
  (default ~/.local/share/aegis/release). The wheel can use
  XDG_CONFIG_HOME/aegis/config.toml. Docker owns project-specific
  postgres_data and redis_data volumes and service logs under its configured
  logging driver. CLI diagnostics go to the terminal. Keep backups, exports
  and keys outside package paths. Stop services explicitly before removal.
  Removing a package leaves operator data, volumes, images and logs in place.
