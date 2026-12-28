"""Isolated package verifier checks. No repository credentials or service access."""

import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import verify_packages as verifier


class BuildTest(unittest.TestCase):
    def test_offline_uses_running_interpreter(self) -> None:
        with (
            TemporaryDirectory() as temp,
            patch.dict(os.environ, UV_PYTHON="3.14.10", GITHUB_TOKEN="synthetic", clear=True),
            patch.object(subprocess, "run") as run,
        ):
            run.return_value = subprocess.CompletedProcess([], 2, b"", b"No interpreter found")
            with self.assertRaisesRegex(RuntimeError, "cli wheel.*exit 2.*No interpreter"):
                verifier.inspect_packages(Path(temp), wheel_only=True)
            self.assertEqual(run.call_args.args[0], ("uv", "build", "--offline", "--wheel"))
            env = run.call_args.kwargs["env"]
            self.assertEqual(env["UV_PYTHON"], sys.executable)
            self.assertEqual(env["UV_OFFLINE"], "1")
            self.assertNotIn("GITHUB_TOKEN", env)

    def test_private_output(self) -> None:
        for code, out, err, label in (
            (0, b"canary", b"", "private marker"),
            (1, b"", b"canary", "private marker"),
            (2, b"", b"secret No such file or directory", "Required file"),
            (3, b"secret", b"unknown", "Unclassified"),
        ):
            with self.subTest(code=code), patch.object(subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], code, out, err)
                with self.assertRaisesRegex(RuntimeError, label) as failure:
                    verifier._run_build(Path("cli"), ("uv",), {}, b"canary")
                self.assertNotRegex(str(failure.exception), "secret|canary")

    def test_launch_errors(self) -> None:
        for exc, label in (
            (subprocess.TimeoutExpired("uv", 150), "timed out"),
            (FileNotFoundError(2, "private"), "errno 2"),
        ):
            with (
                self.subTest(label=label),
                patch.object(subprocess, "run", side_effect=exc),
                self.assertRaisesRegex(RuntimeError, label),
            ):
                verifier._run_build(Path("cli"), ("uv",), {}, b"canary")

    def check_public_failure(
        self,
        tool: str,
        folder: str,
        outcome: subprocess.CompletedProcess[bytes] | OSError | subprocess.TimeoutExpired,
        stage: str,
        expected: str,
    ) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(subprocess, "run") as run:
            if isinstance(outcome, subprocess.CompletedProcess):
                run.return_value = outcome
            else:
                run.side_effect = outcome
            with (
                redirect_stdout(stdout),
                redirect_stderr(stderr),
                self.assertRaises(verifier.BuildFailure) as error,
            ):
                verifier._run_build(
                    Path("/private/fixture") / folder,
                    (tool, "untrusted-argument"),
                    {"SYNTHETIC_TOKEN": "private-value"},
                    b"fixture-marker",
                )
            self.assertTrue(run.call_args.kwargs["capture_output"])
            self.assertEqual(run.call_args.kwargs["timeout"], 150)
        # Even an assertion failure must not echo captured child output.
        self.assertTrue(stdout.getvalue() == f"BEGIN packages / {stage}\n")
        self.assertFalse(stderr.getvalue())
        self.assertTrue(str(error.exception) == f"{stage} {expected}")

    def test_child_diagnostics(self) -> None:
        private = b"\x1b[31m/private/fixture\nSYNTHETIC_TOKEN=private-value\xff"
        for tool, folder, stage, code, cause, expected in (
            (
                "uv",
                "cli",
                "cli wheel",
                2,
                b"No interpreter found",
                "No interpreter found for the requested Python",
            ),
            (
                "uv",
                "backend",
                "backend wheel",
                1,
                b"not found in the cache",
                "Required dependency missing from offline cache",
            ),
            (
                "node",
                "frontend",
                "frontend lock metadata",
                4,
                b"missing locked dependency",
                "Missing locked dependency",
            ),
            (
                "npm",
                "frontend",
                "frontend production build",
                5,
                b"error TS123",
                "TypeScript compilation error",
            ),
            (
                "uv",
                "private-value",
                "package wheel",
                9,
                b"unknown failure",
                "Unclassified build error. Reproduce privately with synthetic inputs",
            ),
        ):
            with self.subTest(code=code):
                self.check_public_failure(
                    tool,
                    folder,
                    subprocess.CompletedProcess([], code, private, cause + private),
                    stage,
                    f"failed (exit {code}): {expected}",
                )

    def test_marker_takes_priority_on_both_streams(self) -> None:
        for code in (0, 7):
            for channel in (0, 1):
                with self.subTest(code=code, channel=channel):
                    streams = [b"No interpreter found", b"private-value"]
                    streams[channel] += b"fixture-marker"
                    self.check_public_failure(
                        "uv",
                        "cli",
                        subprocess.CompletedProcess([], code, *streams),
                        "cli wheel",
                        f"emitted a private marker (exit {code})",
                    )

    def test_launch_diagnostics_do_not_echo_context(self) -> None:
        self.check_public_failure(
            "npm",
            "frontend",
            subprocess.TimeoutExpired(
                "private-value", 150, output=b"private-value", stderr=b"fixture-marker"
            ),
            "frontend production build",
            "timed out after 150s",
        )
        self.check_public_failure(
            "node",
            "frontend",
            FileNotFoundError(2, "private-value", "/private/fixture"),
            "frontend lock metadata",
            "executable or working directory missing (errno 2)",
        )

    def test_unknown_command_is_not_echoed_or_launched(self) -> None:
        with patch.object(subprocess, "run") as run:
            with self.assertRaisesRegex(
                verifier.BuildFailure, "^Unsupported package build command$"
            ):
                verifier._run_build(Path("cli"), ("/private/fixture",), {}, b"fixture-marker")
            run.assert_not_called()

    def test_entry_point_suppresses_private_traceback(self) -> None:
        with (
            patch.object(verifier, "inspect_packages", side_effect=verifier.BuildFailure("safe")),
            self.assertRaises(SystemExit) as error,
        ):
            verifier.main()
        self.assertEqual(error.exception.code, "safe")
        self.assertTrue(error.exception.__suppress_context__)

    def test_normal_success_keeps_both_streams_private(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(subprocess, "run") as run,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            run.return_value = subprocess.CompletedProcess(
                [], 0, b"private-value", b"/private/path"
            )
            verifier._run_build(Path("cli"), ("uv",), {}, b"fixture-marker")
        self.assertTrue(stdout.getvalue() == "BEGIN packages / cli wheel\n")
        self.assertFalse(stderr.getvalue())
