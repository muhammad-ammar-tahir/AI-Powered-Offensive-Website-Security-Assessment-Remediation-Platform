import secrets
from contextlib import contextmanager
from uuid import uuid4

import httpx
import pytest
from typer.testing import CliRunner

from aegis_cli import app


@pytest.mark.parametrize(
    "status,code", [(200, 0), (302, 4), (403, 3), (404, 3), (410, 3), (409, 4)]
)
def test_private_export(tmp_path, monkeypatch, status, code):
    token = secrets.token_urlsafe(32)
    project, report = str(uuid4()), str(uuid4())
    output = tmp_path / "private export.pdf"

    @contextmanager
    def stream(method, url, **kwargs):
        assert method == "GET"
        assert (
            url
            == f"http://127.0.0.1:8765/api/v1/projects/{project}/reports/{report}/download"
        )
        assert kwargs["cookies"] == {"session": token}
        assert not kwargs["follow_redirects"] and not kwargs["trust_env"]
        assert kwargs["params"] == {"format": "pdf"}
        yield httpx.Response(
            status, content=b"%PDF-test", headers={"content-type": "application/pdf"}
        )

    monkeypatch.setattr(httpx, "stream", stream)
    args = ["--release", "reports", "export", project, report, "-o", str(output)]
    result = CliRunner().invoke(app, args, input=token + "\n")
    assert result.exit_code == code and token not in result.output
    if code:
        assert not output.exists()
    else:
        assert (
            output.read_bytes() == b"%PDF-test"
            and output.stat().st_mode & 0o777 == 0o600
        )
        output.write_bytes(b"original")
        assert CliRunner().invoke(app, args, input=token + "\n").exit_code == 5
        assert output.read_bytes() == b"original"
