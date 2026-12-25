"""Common synthetic browser checkpoint for disposable L6 runners."""

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def checkpoint(cli, port, login, saved=None, *, stage=False, triage=False):
    result = subprocess.run(
        ["node", ROOT / "frontend/tests/linux-vm.mjs"],
        input=json.dumps(
            dict(
                cli=str(cli),
                port=port,
                saved=saved,
                stage=stage,
                triage=triage,
                **login,
            )
        ),
        env={
            k: os.environ[k]
            for k in (
                "PATH",
                "HOME",
                "LANG",
                "PLAYWRIGHT_BROWSERS_PATH",
                "XDG_DATA_HOME",
                "XDG_CONFIG_HOME",
            )
            if k in os.environ
        },
        text=True,
        check=False,
        capture_output=True,
        timeout=150,
    )
    if result.returncode:
        for step in (
            "browser",
            "login",
            "project",
            "import",
            "triage",
            "generation",
            "downloads",
        ):
            if "Failed VM check " + step in result.stderr:
                raise SystemExit(f"FAIL Chromium {step}")
        raise SystemExit("FAIL Chromium driver")
    answer = json.loads(result.stdout)
    print(
        "PASS Chromium",
        answer["browser"],
        "same head, project, finding and private PDF/JSON"
        if saved
        else "populated project, synthetic import, private PDF/JSON",
        flush=True,
    )
    return answer
