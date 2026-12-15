import pytest

from tests.unit.test_scan_lifecycle_concurrency import (
    lifecycle_env,  # noqa: F401
    test_cancel_during_running_removes_container_and_rules,
    test_celery_down_at_dispatch_marks_job_failed_not_queued,
    test_concurrent_transitions_only_one_succeeds,
    test_startup_reconciliation_marks_stale_running_job_failed,
    test_worker_exception_transitions_job_to_failed_and_cleans_up,
)

pytestmark = pytest.mark.integration

__all__ = [
    "lifecycle_env",
    "test_cancel_during_running_removes_container_and_rules",
    "test_celery_down_at_dispatch_marks_job_failed_not_queued",
    "test_concurrent_transitions_only_one_succeeds",
    "test_startup_reconciliation_marks_stale_running_job_failed",
    "test_worker_exception_transitions_job_to_failed_and_cleans_up",
]

