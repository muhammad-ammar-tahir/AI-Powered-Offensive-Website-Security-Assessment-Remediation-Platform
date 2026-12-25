"""Sign generated package fixtures only in the private L6 build directory."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from aegis_cli.updates import digest, fingerprint, verify
from platformdirs import user_config_path


def run(*args):
    subprocess.run(args, check=True, timeout=60, capture_output=True)


pin = user_config_path("aegis") / "release.pem"
work = Path.cwd()
if (
    not __debug__
    or work.parent != Path("/tmp")
    or not work.name.startswith("aegis-l6-")
    or pin != work / "config/aegis/release.pem"
    or len(sys.argv) != 2
    or sys.argv[1] not in {"rpm", "deb"}
):
    raise SystemExit("Use verify-linux-upgrade.sh in a disposable workspace")
pin.parent.mkdir(parents=True, mode=0o700)
run(
    "openssl",
    "genpkey",
    "-algorithm",
    "RSA",
    "-pkeyopt",
    "rsa_keygen_bits:2048",
    "-out",
    "test.key",
)
run("openssl", "pkey", "-in", "test.key", "-pubout", "-out", pin)
pin.chmod(0o600)
fmt = sys.argv[1]
plan = {
    "format": fmt,
    "schema": "c32bb1a980dc",
    "previous": "0.2.0",
    "candidate": "0.2.1",
    "runtime": {},
    "sha256": {},
}
for role in ("previous", "candidate"):
    pkg = Path("pair") / (role + "." + fmt)
    plan["sha256"][role] = digest(pkg)
    with tempfile.TemporaryDirectory(dir=".") as tree:
        if fmt == "deb":
            run("dpkg-deb", "-x", pkg, tree)
        else:
            with tempfile.TemporaryFile() as archive:
                subprocess.run(
                    ["rpm2cpio", pkg], stdout=archive, check=True, timeout=60
                )
                archive.seek(0)
                subprocess.run(
                    ["cpio", "-id", "--no-absolute-filenames", "--quiet"],
                    stdin=archive,
                    cwd=tree,
                    check=True,
                    timeout=60,
                )
        plan["runtime"][role] = fingerprint(Path(tree) / "usr/lib/aegis")
manifest = Path("pair/release.json")
manifest.write_text(json.dumps(plan))
run(
    "openssl",
    "dgst",
    "-sha256",
    "-sign",
    "test.key",
    "-out",
    "pair/release.sig",
    manifest,
)
Path("test.key").unlink()
Path("verified").mkdir(mode=0o700)
assert verify(Path("verified"), Path("pair")) == plan
print("Fixture package SHA256", plan["sha256"]["candidate"])
print("PASS temporary OpenSSL signature, package metadata and both package digests")
