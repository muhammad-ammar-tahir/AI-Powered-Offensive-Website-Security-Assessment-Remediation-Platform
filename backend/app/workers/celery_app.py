from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "security_platform",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    # Kombu retries initial connections separately from message publication.
    broker_transport_options={
        "socket_connect_timeout": 1,
        "max_retries": 1,
        "interval_start": 0.2,
    },
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
)

