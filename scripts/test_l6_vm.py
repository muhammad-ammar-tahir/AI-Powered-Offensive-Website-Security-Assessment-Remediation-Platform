"""Offline VM gate tests. No hypervisor, guest, Docker or package operations."""

import subprocess
import tempfile
import unittest
from unittest.mock import patch

import l6_vm as vm


class Gate(unittest.TestCase):
    def test_launch_guards(self):
        with tempfile.TemporaryDirectory() as folder:
            base = vm.Path(folder)
            image = base / "trusted image.raw"
            image.write_bytes(b"synthetic")
            emulator = base / "qemu-system-x86_64"
            emulator.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\" > args\n")
            emulator.chmod(0o700)

            def launch(pin, name):
                return subprocess.run(
                    ["bash", vm.ROOT / "scripts/l6-guest.sh", image, pin, base / name],
                    env={"PATH": f"{base}:/usr/bin:/bin"},
                    check=False,
                    capture_output=True,
                    timeout=10,
                ).returncode

            self.assertNotEqual(launch("0" * 64, "bad"), 0)
            self.assertFalse((base / "bad/args").exists())
            digest = vm.updates.digest(image)
            self.assertEqual(launch(digest, "new guest"), 0)
            args = (base / "new guest/args").read_text().splitlines()
            self.assertEqual(args[args.index("-nic") + 1], "none")
            self.assertEqual(
                args[args.index("-drive") + 1], "file=guest.raw,format=raw,if=virtio"
            )
            self.assertFalse(image.samefile(base / "new guest/guest.raw"))
            self.assertNotEqual(launch(digest, "new guest"), 0)

    def test_missing_reboot(self):
        with self.assertRaisesRegex(SystemExit, "missing guest reboot"):
            vm.transition(
                {"guest": "a", "boot": "one", "next": "rebooted"},
                "rebooted",
                "a",
                "one",
            )

    def test_replacement_guest(self):
        with self.assertRaisesRegex(SystemExit, "different guest"):
            vm.transition(
                {"guest": "a", "boot": "one", "next": "rebooted"},
                "rebooted",
                "b",
                "two",
            )

    def test_skipped_upgrade(self):
        with self.assertRaisesRegex(SystemExit, "out-of-order"):
            vm.transition(
                {"guest": "a", "boot": "two", "next": "upgraded"}, "removed", "a", "two"
            )

    def test_valid_sequence(self):
        state = {"guest": "a", "boot": "one"}
        for index, phase in enumerate(vm.PHASES):
            state["next"] = phase
            boot = "one" if index < 2 else "two"
            vm.transition(state, phase, "a", boot)
            state["boot"] = boot

    def test_unmarked_host(self):
        with (
            patch.object(vm, "GUEST", vm.Path("/nonexistent/l6-test")),
            self.assertRaises(FileNotFoundError),
        ):
            vm.guest()

    def test_packages(self):
        for release, fmt in vm.FORMATS.items():
            with (
                self.subTest(release=release),
                patch.object(vm.shutil, "which", return_value=str(vm.CLI)),
                patch.object(vm.updates, "check_runtime") as verifier,
                patch.object(vm, "command") as run,
            ):
                run.side_effect = [
                    "install ok installed 0.2.1-1 amd64"
                    if fmt == "deb"
                    else "0.2.1-1 x86_64",
                    "aegis 0.2.1",
                ]
                vm.native({"format": fmt, "candidate": "0.2.1"}, "candidate")
                self.assertEqual(
                    run.call_args_list[0].args[0],
                    "rpm" if release == "fedora" else "dpkg-query",
                )
                verifier.assert_called_once()

    def test_wrong_version(self):
        with (
            patch.object(vm.shutil, "which", return_value=str(vm.CLI)),
            patch.object(vm, "command", return_value="0.2.0-1 x86_64"),
            self.assertRaisesRegex(SystemExit, "RPM identity"),
        ):
            vm.native({"format": "rpm", "candidate": "0.2.1"}, "candidate")


if __name__ == "__main__":
    unittest.main()
