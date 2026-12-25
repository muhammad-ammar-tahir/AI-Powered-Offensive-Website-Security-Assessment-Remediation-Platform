import os

from celery import Celery

from app.core.config import get_settings

settings = get_settings()
reports_only = settings.local_only or os.environ.get("AEGIS_REPORTS_ONLY") == "1"

celery_app = Celery(
    "security_platform",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.services.report_jobs"] if reports_only else [
        "app.workers.tasks", "app.services.report_jobs",
    ],
)

celery_app.conf.update(
    # Kombu retries initial connections separately from message publication.
    broker_transport_options={
        "socket_connect_timeout": 1,
        "max_retries": 1,
        "interval_start": 0.2,
    },
    beat_schedule={
        "expire-reports": {
            "task": "app.services.report_jobs.expire_reports",
            "schedule": 300.0,
            "options": {"expires": 240},
        },
        "cleanup-due": {
            "task": "app.workers.tasks.cleanup_due",
            "schedule": 90.0,
            "options": {"expires": 85},
        },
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


# The single-container release must never consume general job deliveries.
if settings.LOCAL_REPORT_WORKER or reports_only:
    celery_app.conf.task_routes = {"app.services.report_jobs.*": {"queue": "reports"}}
if reports_only:
    celery_app.conf.beat_schedule = {
        "expire-reports": celery_app.conf.beat_schedule["expire-reports"]
    }
    celery_app.conf.worker_enable_remote_control = False
