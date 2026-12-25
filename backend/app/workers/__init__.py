from app.workers.celery_app import celery_app, reports_only

__all__ = ["celery_app"]

# Importing health_check registers every job in tasks.py and its startup hook.
if not reports_only:
    from app.workers.tasks import health_check as health_check

    __all__.append("health_check")
