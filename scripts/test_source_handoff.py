"""Offline checks for the pinned historical review ZIP."""

import io
import json
import re
import secrets
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

import source_handoff as handoff


class HandoffTests(unittest.TestCase):
    def test_reviewed_source_and_examples(self):
        manifest = json.loads(handoff.MANIFEST.read_text())
        self.assertEqual(manifest["revision"], handoff.REVISION)
        data = handoff.build(manifest["files"])
        self.assertEqual(handoff.digest(data), manifest["zip_sha256"])
        self.assertEqual(len(data), manifest["zip_bytes"])
        with ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            self.assertEqual({n for n in names if ".env" in n}, handoff.EXAMPLES)
            self.assertEqual(
                {n for n in names if n.endswith((".lock", "package-lock.json"))},
                handoff.LOCKS,
            )
            for name in handoff.EXAMPLES:
                for line in archive.read(name).decode().splitlines():
                    key, _, value = line.partition("=")
                    if re.fullmatch(
                        r"[A-Z_]*(PASSWORD|SECRET|TOKEN|KEY|PASSWORD_URLENCODED)", key
                    ):
                        self.assertTrue(not value or value == "@SERVICE_AUTH_SECRET@")
                    if "://" in value and "@" in value:
                        self.assertTrue(
                            bool(re.search("@(POSTGRES|REDIS)_PASSWORD@", value))
                        )

    def test_forbidden_names_and_missing_locks(self):
        required = handoff.LOCKS | handoff.EXAMPLES
        for extra in (
            "../a",
            "/tmp/a",
            ".git/config",
            "backend/.env.test",
            ".env.release",
            "node_modules/a.js",
            ".venv/a",
            "private.key",
            "backup.aegis",
            "data/records",
            "backend/__pycache__/a",
            "backend/scripts/seed_dev.py",
        ):
            with self.assertRaises(ValueError):
                handoff.validate(required | {extra})
        for name in required:
            with self.assertRaises(ValueError):
                handoff.validate(required - {name})

    def test_unlisted_blob_is_never_read(self):
        files = {name: handoff.digest(b"") for name in handoff.LOCKS | handoff.EXAMPLES}
        tree = b"".join(b"100644 blob safe\t" + n.encode() + b"\0" for n in files)
        tree += b"100644 blob excluded\tlocal.env\0"

        def read(*args):
            if args[0] == "ls-tree":
                return tree
            self.assertEqual(args, ("cat-file", "blob", "safe"))
            return b""

        with patch.object(handoff, "git", read):
            handoff.build(files)

    def test_private_marker_and_symlink_fail_closed(self):
        marker = secrets.token_hex(32).encode()
        for payload, mode in (
            (marker, 0o100644),
            (b"../file", 0o120777),
            (b"ghp_" + secrets.token_hex(18).encode(), 0o100644),
        ):
            buf = io.BytesIO()
            files = {}
            with ZipFile(buf, "w") as archive:
                for name in sorted(handoff.LOCKS | handoff.EXAMPLES):
                    info = ZipInfo(name)
                    info.external_attr = mode << 16
                    archive.writestr(info, payload)
                    files[name] = handoff.digest(payload)
            with self.assertRaises(ValueError) as error:
                handoff.inspect(buf.getvalue(), files, (marker,))
            self.assertNotIn(payload.decode(), str(error.exception))


if __name__ == "__main__":
    unittest.main()
