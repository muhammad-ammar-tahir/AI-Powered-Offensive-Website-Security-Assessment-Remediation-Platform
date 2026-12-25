import json
import secrets
from uuid import uuid4

import httpx
import pytest
from typer.testing import CliRunner

from aegis_cli import app


@pytest.mark.parametrize("status", [200, 401, 403, 404, 500])
def test_findings_session(monkeypatch, status):
    project, finding = str(uuid4()), str(uuid4())
    token = secrets.token_urlsafe(32)
    row = {"project_id": project, "id": finding, "synthetic": True}
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        assert kwargs["cookies"] == {"session": token}
        assert kwargs["trust_env"] is kwargs["follow_redirects"] is False
        assert url.startswith(
            f"http://127.0.0.1:9876/api/v1/projects/{project}/findings"
        )
        if url.endswith(finding):
            data = {
                **row,
                "batch": {"project_id": project},
                "observation": {"finding_id": finding},
            }
        else:
            assert kwargs["params"] == {"offset": 10, "limit": 5}
            data = [row]
        return httpx.Response(
            status,
            request=httpx.Request("GET", url),
            json=data if status == 200 else {"error": token},
        )

    monkeypatch.setattr(httpx, "get", get)
    for args in (
        ["list", project, "--offset", "10", "--limit", "5"],
        ["show", project, finding],
    ):
        result = CliRunner().invoke(
            app, ["--release", "--port", "9876", "findings", *args], input=token + "\n"
        )
        assert result.exit_code == (0 if status == 200 else 4 if status == 500 else 3)
        assert token not in result.output
        if not result.exit_code:
            data = json.loads(result.stdout)
            assert (data[0] if isinstance(data, list) else data)["id"] == finding
    assert len(calls) == 2
