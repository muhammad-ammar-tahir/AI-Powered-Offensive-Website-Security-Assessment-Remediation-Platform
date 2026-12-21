import os
import subprocess
import sys
import time
import uuid

import pytest
import redis

from app.core.config import get_settings
from app.workers.celery_app import celery_app
from app.workers.tasks import health_check


def _require_redis() -> None:
    settings = get_settings()
    assert settings.CELERY_BROKER_URL
    try:
        with redis.from_url(
            settings.CELERY_BROKER_URL,
            socket_connect_timeout=2.0,
            socket_timeout=2.0,
        ) as client:
            client.ping()
    except redis.exceptions.ConnectionError:
        pytest.skip("Redis broker not reachable for integration test")


@pytest.mark.integration
def test_celery_real_worker_executes_task_via_redis() -> None:
    """Start a real Celery worker subprocess, call .delay(), and assert result via Redis."""
    _require_redis()

    for connection in (celery_app.connection_for_read(), celery_app.connection_for_write()):
        with connection:
            endpoint = (connection.hostname, connection.port, connection.virtual_host)
            assert endpoint == ("127.0.0.1", 56379, "1")
    params = celery_app.backend.connparams
    endpoint = (params["host"], params["port"], params["db"])
    assert endpoint == ("127.0.0.1", 56379, 2)

    node_name = f"integration_{uuid.uuid4().hex[:8]}@localhost"
    env = os.environ.copy()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "app.workers.celery_app:celery_app",
            "worker",
            "--loglevel=INFO",
            "--concurrency=1",
            "--pool=solo",
            "-n",
            node_name,
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        # Give worker brief startup time to connect to Redis and subscribe
        time.sleep(2.5)
        async_result = health_check.delay()
        result = async_result.get(timeout=20)
        assert result == {"status": "worker_ready"}
        key = celery_app.backend.get_key_for_task(async_result.id)
        for db, name in enumerate(("REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND")):
            with redis.from_url(os.environ[name], socket_timeout=2) as client:
                assert client.exists(key) == int(db == 2)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

