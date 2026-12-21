import asyncio
import os
import secrets
import subprocess
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app import main


@pytest.mark.parametrize("key", ["APP_SECRET_KEY", "SERVICE_AUTH_SECRET"])
def test_invalid_secret_blocks_import(key: str) -> None:
    value = " " if key == "APP_SECRET_KEY" else secrets.token_hex(31)
    result = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        env={**os.environ, key: value},
        capture_output=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert key.encode() in result.stderr
    if value.strip():
        assert value.encode() not in result.stderr


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["none", "postgres", "redis", "timeout"])
async def test_readiness(failure: str) -> None:
    engine = MagicMock()
    connection = engine.connect.return_value.__aenter__.return_value
    ping = AsyncMock(return_value=True)
    marker = "fixture-private"
    if failure == "postgres":
        connection.execute.side_effect = ConnectionError(f"postgresql://{marker}@db")
    elif failure == "redis":
        ping.side_effect = ConnectionError(f"redis://{marker}@cache")
    elif failure == "timeout":

        async def hang() -> None:
            await asyncio.sleep(10)

        ping.side_effect = hang

    with (
        patch.object(main, "async_engine", engine),
        patch("app.main.Redis.ping", ping),
        patch.object(main, "READINESS_TIMEOUT_SECONDS", 0.1),
        patch.object(main, "reconcile_stale_scans", AsyncMock(return_value=[])) as startup,
    ):
        async with (
            main.app.router.lifespan_context(main.app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=main.app), base_url="http://test"
            ) as client,
        ):
            startup.assert_awaited_once()
            assert (await client.get("/health")).status_code == 200
            engine.connect.assert_not_called()
            ping.assert_not_awaited()
            async with asyncio.timeout(2):
                response = await client.get("/ready")
            assert response.status_code == (200 if failure == "none" else 503)
            assert response.json() == {"status": "ready" if failure == "none" else "degraded"}
            assert response.headers["cache-control"] == "no-store"
            assert marker not in str(response.headers)
            connection.execute.assert_awaited_once()
            if failure != "postgres":
                ping.assert_awaited_once()
