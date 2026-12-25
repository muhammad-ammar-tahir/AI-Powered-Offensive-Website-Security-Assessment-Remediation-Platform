import uuid
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.models import ScanJob
from app.models.enums import ScanStatus
from app.models.scan_job import ScanCleanupTask
from app.repositories.scans import ScanRepository
from app.services.scan_state import (
    flush_published_events,
    transition,
)


@pytest_asyncio.fixture
async def cleanup_db(test_database_url: str) -> AsyncIterator[AsyncSession]:
    url = make_url(test_database_url)

    if not (
        get_settings().APP_ENV == "test"
        and url.drivername == "postgresql+psycopg"
        and url.host in {"127.0.0.1", "localhost"}
        and url.port == 55432
        and url.database == "aegis_test"
        and url.username == "security_test"
        and not url.query
    ):
        raise RuntimeError("Unsafe database destination")

    engine = create_async_engine(
        url,
        poolclass=NullPool,
    )

    try:
        async with engine.connect() as conn:
            identity = (
                await conn.execute(
                    text(
                        "SELECT current_database(), "
                        "current_user, current_schema()"
                    )
                )
            ).one()

            assert tuple(identity) == (
                "aegis_test",
                "security_test",
                "public",
            )

            revision = (
                await conn.execute(
                    text(
                        "SELECT version_num "
                        "FROM alembic_version"
                    )
                )
            ).scalar_one()

            assert revision == "c32bb1a980dc"

            for table in (
                "scan_jobs",
                "scan_events",
                "scan_cleanup_tasks",
            ):
                await conn.execute(
                    text(
                        f"CREATE TEMP TABLE {table} "
                        f"(LIKE public.{table} INCLUDING ALL) "
                        "ON COMMIT PRESERVE ROWS"
                    )
                )

                isolated = (
                    await conn.execute(
                        text(
                            "SELECT to_regclass(:name) = "
                            "to_regclass(:temp_name)"
                        ),
                        {
                            "name": table,
                            "temp_name": f"pg_temp.{table}",
                        },
                    )
                ).scalar_one()

                assert isolated is True

            await conn.commit()

            async with AsyncSession(
                bind=conn,
                expire_on_commit=False,
            ) as db:
                yield db

    finally:
        await engine.dispose()


async def create_job(db: AsyncSession) -> ScanJob:
    job = ScanJob(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        status=ScanStatus.QUEUED,
    )

    db.add(job)
    await db.commit()

    return job


async def change_state(db: AsyncSession, job: ScanJob, target: ScanStatus) -> None:
    await transition(
        db,
        job,
        target,
        publisher=AsyncMock(),
    )


async def get_cleanup(db: AsyncSession, job_id: uuid.UUID) -> ScanCleanupTask | None:
    return await db.get(
        ScanCleanupTask,
        job_id,
        populate_existing=True,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "terminal_state",
    [
        ScanStatus.COMPLETED,
        ScanStatus.FAILED,
        ScanStatus.ABORTED,
    ],
)
async def test_terminal_transition_registers_cleanup(
    cleanup_db: AsyncSession,
    terminal_state: ScanStatus,
) -> None:
    db = cleanup_db
    job = await create_job(db)

    await change_state(db, job, ScanStatus.RUNNING)
    await db.commit()
    await flush_published_events(db)

    record = await get_cleanup(db, job.id)

    assert record is not None
    assert record.status == "awaiting_terminal"
    assert record.attempts == 0
    assert record.next_attempt_at is None

    await change_state(db, job, terminal_state)
    await db.commit()
    await flush_published_events(db)

    record = await get_cleanup(db, job.id)

    assert record.status == "pending"  # type: ignore[union-attr]  # Fixture inserted this row.
    assert record.next_attempt_at is not None  # type: ignore[union-attr]  # Fixture inserted this row.
    assert record.completed_at is None  # type: ignore[union-attr]  # Fixture inserted this row.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "terminal_state",
    [ScanStatus.ABORTED, ScanStatus.FAILED],
)
async def test_queued_terminal_transition_registers_cleanup(
    cleanup_db: AsyncSession,
    terminal_state: ScanStatus,
) -> None:
    db = cleanup_db
    job = await create_job(db)

    assert await get_cleanup(db, job.id) is None

    await change_state(db, job, terminal_state)
    await db.commit()
    await flush_published_events(db)

    record = await get_cleanup(db, job.id)

    assert record is not None
    assert record.status == "pending"
    assert record.next_attempt_at is not None


@pytest.mark.asyncio
async def test_running_transition_cleanup_rolls_back(
    cleanup_db: AsyncSession,
) -> None:
    db = cleanup_db
    job = await create_job(db)
    job_id = job.id

    await change_state(db, job, ScanStatus.RUNNING)

    record = await get_cleanup(db, job_id)

    assert record is not None
    assert record.status == "awaiting_terminal"

    await db.rollback()

    restored_job = await db.get(ScanJob, job_id)

    assert restored_job.status == ScanStatus.QUEUED  # type: ignore[union-attr]  # Fixture inserted this row.
    assert await get_cleanup(db, job_id) is None


@pytest.mark.asyncio
async def test_terminal_transition_cleanup_rolls_back(
    cleanup_db: AsyncSession,
) -> None:
    db = cleanup_db
    job = await create_job(db)
    job_id = job.id

    await change_state(db, job, ScanStatus.RUNNING)
    await db.commit()
    await flush_published_events(db)

    await change_state(db, job, ScanStatus.COMPLETED)

    record = await get_cleanup(db, job_id)
    assert record.status == "pending"  # type: ignore[union-attr]  # Fixture inserted this row.

    await db.rollback()

    restored_job = await db.get(ScanJob, job_id)
    restored_record = await get_cleanup(db, job_id)

    assert restored_job.status == ScanStatus.RUNNING  # type: ignore[union-attr]  # Fixture inserted this row.
    assert restored_record.status == "awaiting_terminal"  # type: ignore[union-attr]  # Fixture inserted this row.
    assert restored_record.next_attempt_at is None  # type: ignore[union-attr]  # Fixture inserted this row.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "existing_status",
    ["pending", "completed"],
)
async def test_duplicate_registration_preserves_cleanup_record(
    cleanup_db: AsyncSession,
    existing_status: str,
) -> None:
    from datetime import UTC, datetime, timedelta

    from app.services.scan_state import (
        _register_cleanup_obligation,
    )

    db = cleanup_db
    job = await create_job(db)

    await change_state(db, job, ScanStatus.RUNNING)
    await db.commit()
    await flush_published_events(db)

    await change_state(db, job, ScanStatus.COMPLETED)
    await db.commit()
    await flush_published_events(db)

    record = await get_cleanup(db, job.id)

    now = datetime.now(UTC)
    retry_at = now + timedelta(minutes=5)

    record.status = existing_status  # type: ignore[union-attr]  # Fixture inserted this row.
    record.attempts = 3  # type: ignore[union-attr]  # Fixture inserted this row.
    record.container_id = "original-container"  # type: ignore[union-attr]  # Fixture inserted this row.
    record.last_error = (  # type: ignore[union-attr]  # Fixture inserted this row.
        "Mock cleanup failure"
        if existing_status == "pending"
        else None
    )
    record.next_attempt_at = (  # type: ignore[union-attr]  # Fixture inserted this row.
        retry_at
        if existing_status == "pending"
        else None
    )
    record.completed_at = (  # type: ignore[union-attr]  # Fixture inserted this row.
        now
        if existing_status == "completed"
        else None
    )

    await db.commit()
    await db.refresh(record)

    expected = {
        field: getattr(record, field)
        for field in (
            "status",
            "attempts",
            "container_id",
            "last_error",
            "next_attempt_at",
            "completed_at",
            "updated_at",
        )
    }

    # Simulate stale input to duplicate registration without editing the terminal row.
    db.expunge(job)
    job.container_id = "different-container"

    await _register_cleanup_obligation(
        db,
        job,
        ScanStatus.COMPLETED,
        now + timedelta(minutes=10),
    )

    await db.commit()

    restored = await get_cleanup(db, job.id)

    for field, value in expected.items():
        assert getattr(restored, field) == value, (
            f"Existing cleanup field overwritten: {field}"
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reported_container_id,expected_container_id",
    [
        (None, "original-container"),
        ("confirmed-container", "confirmed-container"),
    ],
)
async def test_terminal_registration_preserves_container_identity(
    cleanup_db: AsyncSession,
    reported_container_id: str | None,
    expected_container_id: str | None,
) -> None:
    db = cleanup_db
    job = await create_job(db)

    await transition(db, job, ScanStatus.RUNNING, worker_id="fixture", publisher=AsyncMock())
    await db.commit()
    await flush_published_events(db)

    record = await get_cleanup(db, job.id)
    assert record is not None
    record.container_id = "original-container"

    assert await ScanRepository.record_heartbeat(
        db, job.id, "fixture", container_id=reported_container_id
    )
    await db.commit()

    await transition(db, job, ScanStatus.COMPLETED, worker_id="fixture", publisher=AsyncMock())
    await db.commit()
    await flush_published_events(db)

    record = await get_cleanup(db, job.id)

    assert record.status == "pending"  # type: ignore[union-attr]  # Fixture inserted this row.
    assert record.container_id == expected_container_id  # type: ignore[union-attr]  # Fixture inserted this row.


@pytest.mark.asyncio
async def test_rejected_transition_preserves_cleanup_record(
    cleanup_db: AsyncSession,
) -> None:
    from app.services.scan_state import (
        InvalidTransitionError,
    )

    db = cleanup_db
    job = await create_job(db)

    await change_state(db, job, ScanStatus.RUNNING)
    await db.commit()
    await flush_published_events(db)

    job_id = job.id

    with pytest.raises(InvalidTransitionError):
        await transition(
            db,
            job,
            ScanStatus.ABORTED,
            expected_state=ScanStatus.QUEUED,
            publisher=AsyncMock(),
        )

    await db.rollback()

    restored_job = await db.get(ScanJob, job_id)
    record = await get_cleanup(db, job_id)

    assert restored_job.status == ScanStatus.RUNNING  # type: ignore[union-attr]  # Fixture inserted this row.
    assert record.status == "awaiting_terminal"  # type: ignore[union-attr]  # Fixture inserted this row.
    assert record.attempts == 0  # type: ignore[union-attr]  # Fixture inserted this row.
    assert record.next_attempt_at is None  # type: ignore[union-attr]  # Fixture inserted this row.


async def create_cleanup_record(
    db: AsyncSession,
    *,
    status: str="pending",
    container_id: str | None="mock-container",
    attempts: int=0,
    future: bool=False,
) -> ScanCleanupTask:
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)

    record = ScanCleanupTask(
        job_id=uuid.uuid4(),
        container_id=container_id,
        status=status,
        attempts=attempts,
        next_attempt_at=(
            now + timedelta(hours=1)
            if future
            else now - timedelta(seconds=1)
        ),
        completed_at=(
            now if status == "completed" else None
        ),
    )

    db.add(record)
    await db.commit()
    await db.refresh(record)

    return record


@pytest.mark.asyncio
async def test_cleanup_processor_completes_record(cleanup_db: AsyncSession) -> None:
    from app.services.scan_cleanup import process_pending_cleanup
    from app.services.worker_supervisor import ScanWorker

    db = cleanup_db
    record = await create_cleanup_record(db)
    job_id = record.job_id

    worker = AsyncMock(spec=ScanWorker)
    worker.cleanup_job.return_value = {
        "container": "removed",
        "rules": "removed",
    }

    outcome = await process_pending_cleanup(
        db,
        scan_worker=worker,
    )

    await db.commit()
    await db.refresh(record)

    assert outcome == "completed"
    assert record.status == "completed"
    assert record.attempts == 1
    assert record.completed_at is not None
    assert record.next_attempt_at is None
    assert record.last_error is None

    worker.cleanup_job.assert_awaited_once_with(
        str(job_id),
        container_id="mock-container",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario,expected_error",
    [
        ("exception", "supervisor_cleanup_failed"),
        ("timeout", "cleanup_timeout"),
        ("invalid_response", "cleanup_response_unverified"),
        ("missing_identity", "resource_identity_unverified"),
    ],
)
async def test_cleanup_processor_preserves_failed_records(
    cleanup_db: AsyncSession,
    scenario: str,
    expected_error: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    from datetime import timedelta

    from app.services import scan_cleanup
    from app.services.worker_supervisor import ScanWorker

    db = cleanup_db

    record = await create_cleanup_record(
        db,
        container_id=(
            None
            if scenario == "missing_identity"
            else "mock-container"
        ),
    )

    worker = AsyncMock(spec=ScanWorker)

    if scenario == "exception":
        worker.cleanup_job.side_effect = RuntimeError(
            "mock-sensitive-infrastructure-detail"
        )

    elif scenario == "timeout":
        async def blocked_cleanup(*args: object, **kwargs: object) -> None:
            await asyncio.Event().wait()

        worker.cleanup_job.side_effect = blocked_cleanup

        monkeypatch.setattr(
            scan_cleanup,
            "CLEANUP_TIMEOUT_SECONDS",
            0.01,
        )

    elif scenario == "invalid_response":
        worker.cleanup_job.return_value = {
            "container": "unknown",
            "rules": "unknown",
        }

    outcome = await scan_cleanup.process_pending_cleanup(
        db,
        scan_worker=worker,
    )

    await db.commit()
    await db.refresh(record)

    assert outcome == "retry_scheduled"
    assert record.status == "pending"
    assert record.attempts == 1
    assert record.completed_at is None
    assert record.last_error == expected_error

    assert record.next_attempt_at == (
        record.updated_at + timedelta(seconds=30)
    )

    assert (
        "mock-sensitive-infrastructure-detail"
        not in record.last_error
    )

    if scenario == "missing_identity":
        worker.cleanup_job.assert_not_called()
    else:
        worker.cleanup_job.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,future",
    [
        ("awaiting_terminal", False),
        ("completed", False),
        ("pending", True),
    ],
)
async def test_cleanup_processor_skips_ineligible_records(
    cleanup_db: AsyncSession,
    status: str,
    future: bool,
) -> None:
    from app.services.scan_cleanup import process_pending_cleanup
    from app.services.worker_supervisor import ScanWorker

    db = cleanup_db

    record = await create_cleanup_record(
        db,
        status=status,
        future=future,
    )

    worker = AsyncMock(spec=ScanWorker)

    outcome = await process_pending_cleanup(
        db,
        scan_worker=worker,
    )

    await db.commit()
    await db.refresh(record)

    assert outcome == "no_pending_cleanup"
    assert record.status == status
    assert record.attempts == 0

    worker.cleanup_job.assert_not_called()


@pytest.mark.asyncio
async def test_cleanup_processor_transaction_rollback(
    cleanup_db: AsyncSession,
) -> None:
    from app.services.scan_cleanup import process_pending_cleanup
    from app.services.worker_supervisor import ScanWorker

    db = cleanup_db
    record = await create_cleanup_record(db)
    job_id = record.job_id

    worker = AsyncMock(spec=ScanWorker)

    worker.cleanup_job.return_value = {
        "container": "removed",
        "rules": "removed",
    }

    outcome = await process_pending_cleanup(
        db,
        scan_worker=worker,
    )

    assert outcome == "completed"

    await db.rollback()

    restored = await get_cleanup(db, job_id)

    assert restored.status == "pending"  # type: ignore[union-attr]  # Fixture inserted this row.
    assert restored.attempts == 0  # type: ignore[union-attr]  # Fixture inserted this row.
    assert restored.completed_at is None  # type: ignore[union-attr]  # Fixture inserted this row.


@pytest.mark.asyncio
async def test_cleanup_processor_successful_retry(cleanup_db: AsyncSession) -> None:
    from datetime import UTC, datetime, timedelta

    from app.services.scan_cleanup import process_pending_cleanup
    from app.services.worker_supervisor import ScanWorker

    db = cleanup_db
    record = await create_cleanup_record(db)

    worker = AsyncMock(spec=ScanWorker)

    worker.cleanup_job.side_effect = [
        RuntimeError("Mock temporary failure"),
        {
            "container": "not_found",
            "verified_job_id": str(record.job_id),
            "rules": "removed",
        },
    ]

    first = await process_pending_cleanup(
        db,
        scan_worker=worker,
    )

    await db.commit()
    await db.refresh(record)

    assert first == "retry_scheduled"
    assert record.attempts == 1
    assert record.status == "pending"

    record.next_attempt_at = (
        datetime.now(UTC) - timedelta(seconds=1)
    )

    await db.commit()

    second = await process_pending_cleanup(
        db,
        scan_worker=worker,
    )

    await db.commit()
    await db.refresh(record)

    assert second == "completed"
    assert record.status == "completed"
    assert record.attempts == 2
    assert record.last_error is None
    assert record.next_attempt_at is None
    assert record.completed_at is not None

    assert worker.cleanup_job.await_count == 2



@pytest.mark.asyncio
async def test_local_completion_preserves_prior_resource_identity(
    cleanup_db: AsyncSession,
) -> None:
    db = cleanup_db
    job = await create_job(db)
    await change_state(db, job, ScanStatus.RUNNING)
    record = await get_cleanup(db, job.id)
    assert record is not None
    record.container_id = "legacy-resource"
    await db.flush()
    await transition(
        db, job, ScanStatus.COMPLETED, publisher=AsyncMock(),
        result_summary={"execution_path": "local_fixture"},
    )
    await db.commit()
    await flush_published_events(db)
    pending = await get_cleanup(db, job.id)
    assert pending is not None and pending.status == "pending"
    assert pending.container_id == "legacy-resource"
    assert pending.completed_at is None and pending.next_attempt_at is not None
