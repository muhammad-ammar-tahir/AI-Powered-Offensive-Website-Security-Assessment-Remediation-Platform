import os
import subprocess
import sys
import time
import uuid

import pytest
import redis

from app.core.config import get_settings
from app.workers.tasks import health_check


def _require_redis() -> None:
    settings = get_settings()
    try:
        client = redis.from_url(settings.REDIS_URL, socket_connect_timeout=2.0)
        client.ping()
        client.close()
    except Exception as exc:
        pytest.skip(f"Redis broker not reachable for integration test: {exc}")


@pytest.mark.integration
def test_celery_real_worker_executes_task_via_redis() -> None:
    """Start a real Celery worker subprocess, call .delay(), and assert result via Redis."""
    _require_redis()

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
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        # Give worker brief startup time to connect to Redis and subscribe
        time.sleep(2.5)
        async_result = health_check.delay()
        result = async_result.get(timeout=20)
        assert result == {"status": "worker_ready"}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

