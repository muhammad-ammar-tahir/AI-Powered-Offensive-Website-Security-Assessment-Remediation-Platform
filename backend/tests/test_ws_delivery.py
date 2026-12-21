"""Exercise the socket transport against real PostgreSQL and Redis, without HTTP."""

import json
import time
from unittest.mock import patch
from urllib.parse import urlsplit

import anyio
import pytest
import redis
import redis.asyncio as aioredis
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from app.main import app
from app.services.scan_state import build_event_envelope, default_redis_publisher, scan_channel
from tests.unit.test_ws_scans import ws_env as ws_env


@pytest.mark.parametrize("service_publish", [False, True])
def test_stage_frame(ws_env: dict[str, str], service_publish: bool) -> None:
    job_id = ws_env["job_id"]
    channel = scan_channel(job_id)
    envelope = build_event_envelope(
        "scan.stage", {"jobId": job_id, "stage": "fixture", "progress": 23}
    )
    with (
        redis.Redis.from_url(get_settings().REDIS_URL, socket_timeout=1) as publisher,
        patch.object(aioredis, "from_url", wraps=aioredis.from_url) as connections,
        TestClient(app) as client,
    ):
        client.cookies.set(get_settings().SESSION_COOKIE_NAME, ws_env["head_token"])
        with client.websocket_connect(f"/api/v1/ws/scans/{job_id}") as socket:
            deadline = time.monotonic() + 2
            while not publisher.pubsub_numsub(channel)[0][1]:
                assert time.monotonic() < deadline, "No Redis subscription for this job"
                time.sleep(0.01)

            deadline = time.monotonic() + 2
            if service_publish:
                socket.portal.call(default_redis_publisher, channel, json.dumps(envelope))
            else:
                assert publisher.publish(channel, json.dumps(envelope)) == 1

            # Pub/sub spans logical databases. Delivery alone cannot prove DB selection.
            endpoints = []
            for call in connections.call_args_list:
                url = urlsplit(call.args[0])
                endpoints.append((url.hostname, url.port, url.path))
            assert endpoints == [("127.0.0.1", 56379, "/0")] * (2 if service_publish else 1)

            async def receive_text() -> str:
                # TestClient's public receive_json has no timeout. Bound its ASGI receive.
                with anyio.fail_after(deadline - time.monotonic()):
                    frame = await socket._send_rx.receive()
                    assert frame["type"] == "websocket.send"
                    return str(frame["text"])

            assert json.loads(socket.portal.call(receive_text)) == envelope
            assert time.monotonic() < deadline


def test_missing_cookie_closes_socket(ws_env: dict[str, str]) -> None:
    with (
        TestClient(app) as client,
        pytest.raises(WebSocketDisconnect) as denied,
        client.websocket_connect(f"/api/v1/ws/scans/{ws_env['job_id']}"),
    ):
        pytest.fail("Socket accepted an unauthenticated client")
    assert denied.value.code in {4401, 1008}
