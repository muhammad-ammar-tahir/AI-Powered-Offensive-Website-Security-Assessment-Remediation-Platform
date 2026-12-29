"""Reproduce a local source review ZIP using the exact reviewed file list."""

import argparse
import hashlib
import io
import json
import re
import stat
import subprocess
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
REVISION = "15a1e08960baa7ca9aba5bc076949d29e85194f8"
MANIFEST = ROOT / "docs/handoff/15a1e08.manifest.json"
LOCKS = {"backend/uv.lock", "cli/uv.lock", "frontend/package-lock.json"}
EXAMPLES = {
    ".env.example",
    "backend/.env.example",
    "backend/tests/test.env.example",
    "frontend/.env.example",
}
SENSITIVE = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[a-zA-Z0-9]{36}|"
    rb"github_pat_[a-zA-Z0-9_]{70}|AKIA[A-Z0-9]{16}|sk-[A-Za-z0-9_-]{40}"
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args], cwd=ROOT, stderr=subprocess.DEVNULL
    )


def validate(names):
    if not LOCKS | EXAMPLES <= set(names):
        raise ValueError("required lock or configuration example missing")
    for name in names:
        parts = name.lower().split("/")
        if (
            not re.fullmatch(r"[a-zA-Z0-9_./-]+", name)
            or set(parts)
            & {
                "",
                ".",
                "..",
                ".git",
                "node_modules",
                "vendor",
                ".venv",
                "venv",
                "__pycache__",
                "dist",
                "build",
                "data",
                "backups",
                "credentials",
                "secrets",
                "logs",
                "coverage",
                "seed_dev.py",
            }
            or any("cache" in p for p in parts[:-1])
            or (".env" in name.lower() and name not in EXAMPLES)
            or name.lower().endswith(
                (
                    ".db",
                    ".sqlite",
                    ".sql",
                    ".pem",
                    ".key",
                    ".bak",
                    ".aegis",
                    ".zip",
                    ".tar",
                    ".gz",
                    ".log",
                    ".pyc",
                )
            )
            and name != "backend/release-init.sql"
        ):
            raise ValueError("unsafe source name")


def inspect(data, files, markers=()):
    validate(files)
    with ZipFile(io.BytesIO(data)) as archive:
        if archive.namelist() != sorted(files):
            raise ValueError("unexpected, missing or duplicate member")
        for info in archive.infolist():
            if not stat.S_ISREG(info.external_attr >> 16):
                raise ValueError("unexpected file type")
            content = archive.read(info)
            if any(m in content for m in markers) or SENSITIVE.search(content):
                raise ValueError("private marker or credential signature")
            if digest(content) != files[info.filename]:
                raise ValueError("source checksum mismatch")


def build(files):
    validate(files)
    tree = {}
    for row in git("ls-tree", "-rz", REVISION).split(b"\0"):
        if row:
            meta, name = row.split(b"\t", 1)
            tree[name.decode()] = meta.decode().split()
    buf = io.BytesIO()
    with ZipFile(buf, "w") as archive:
        for name in sorted(files):
            mode, kind, oid = tree[name]
            if kind != "blob" or mode not in ("100644", "100755"):
                raise ValueError("regular source files only")
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = int(mode, 8) << 16
            archive.writestr(info, git("cat-file", "blob", oid))
    data = buf.getvalue()
    inspect(data, files)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text())
    if manifest["revision"] != REVISION:
        raise ValueError("unreviewed revision")
    data = build(manifest["files"])
    if digest(data) != manifest["zip_sha256"]:
        raise ValueError("archive checksum mismatch")
    with args.destination.open("xb") as out:
        out.write(data)
    print(len(manifest["files"]), "reviewed files verified", digest(data))


if __name__ == "__main__":
    main()
