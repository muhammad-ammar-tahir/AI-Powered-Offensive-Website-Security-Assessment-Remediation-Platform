import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.enums import ScanExecutionMode, ScanStatus
from app.services.scan_state import InvalidTransitionError
from app.services.worker_supervisor import ScanWorker
from app.workers import tasks


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario,expected_status",
    [
        ("missing", "missing"),
        ("running", "running"),
        ("completed", "completed"),
        ("failed", "failed"),
        ("aborted", "aborted"),
        ("claim_conflict", "conflict"),
        ("database_failure", "failed"),
    ],
)
async def test_unclaimed_worker_does_not_cleanup(
    scenario: str,
    expected_status: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = str(uuid.uuid4())

    worker = AsyncMock(spec=ScanWorker)
    db = AsyncMock()

    factory = MagicMock()
    factory.return_value.__aenter__.return_value = db

    job = MagicMock()
    job.id = uuid.UUID(job_id)
    job.execution_mode = ScanExecutionMode.SIMULATION

    states = {
        "running": ScanStatus.RUNNING,
        "completed": ScanStatus.COMPLETED,
        "failed": ScanStatus.FAILED,
        "aborted": ScanStatus.ABORTED,
    }

    job.status = states.get(scenario, ScanStatus.QUEUED)

    result = MagicMock()
    result.scalar_one_or_none.return_value = (
        None if scenario == "missing" else job
    )

    db.execute.return_value = result

    monkeypatch.setattr(tasks, "job_denial_reason", AsyncMock(return_value=None))
    transition_mock = AsyncMock()

    if scenario == "claim_conflict":
        transition_mock.side_effect = InvalidTransitionError(
            ScanStatus.QUEUED,
            ScanStatus.RUNNING,
        )

    if scenario == "database_failure":
        db.execute.side_effect = RuntimeError(
            "Mock database failure before claim"
        )

    monkeypatch.setattr(
        tasks,
        "transition",
        transition_mock,
    )

    response = await tasks._execute_scan(
        job_id,
        session_factory=factory,
        scan_worker=worker,
    )

    assert response["status"] == expected_status

    worker.spawn.assert_not_called()
    worker.cleanup_job.assert_not_called()
    db.commit.assert_not_called()

    if scenario == "claim_conflict":
        transition_mock.assert_awaited_once()
        db.rollback.assert_awaited_once()
    else:
        transition_mock.assert_not_called()

    assert db.execute.await_count == 1
