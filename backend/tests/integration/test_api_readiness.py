"""Run via scripts.verify_test --b1 against the disposable migrated database."""

import os

from fastapi.testclient import TestClient


def test_api_readiness(client: TestClient) -> None:
    expected = os.environ.get("AEGIS_EXPECT_READY", "ready")
    assert expected in {"ready", "degraded"}
    assert client.get("/health").json()["status"] == "ok"
    response = client.get("/ready")
    assert response.status_code == (200 if expected == "ready" else 503)
    assert response.json() == {"status": expected}
