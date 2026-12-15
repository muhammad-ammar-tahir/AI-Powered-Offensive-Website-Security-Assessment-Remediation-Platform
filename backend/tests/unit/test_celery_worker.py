from app.workers.celery_app import celery_app
from app.workers.tasks import health_check


def test_celery_configuration() -> None:
    assert celery_app.main == "security_platform"
    assert celery_app.conf.task_serializer == "json"
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.worker_prefetch_multiplier == 1
    assert celery_app.conf.timezone == "UTC"
    assert celery_app.conf.task_track_started is True


def test_health_check_eager_delay() -> None:
    prev_eager = celery_app.conf.task_always_eager
    celery_app.conf.task_always_eager = True
    try:
        result = health_check.delay()
        assert result.get(timeout=5) == {"status": "worker_ready"}
    finally:
        celery_app.conf.task_always_eager = prev_eager

