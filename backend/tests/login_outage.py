"""Run only during the isolated P4 Redis outage."""

import secrets
import time

import pytest
from fastapi.testclient import TestClient


def test_login_outage(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    marker = secrets.token_hex(20)
    start = time.monotonic()
    result = client.post(
        "/api/v1/auth/login",
        json={
            "email": f"{marker}@example.invalid",
            "password": marker,
        },
    )
    assert time.monotonic() - start < 4
    assert result.status_code == 503
    assert result.json() == {"detail": "Sign-in temporarily unavailable"}
    assert "set-cookie" not in result.headers
    assert marker not in caplog.text + result.text
