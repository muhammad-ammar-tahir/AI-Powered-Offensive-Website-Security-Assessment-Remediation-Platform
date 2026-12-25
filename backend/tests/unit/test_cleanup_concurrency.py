import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.config import get_settings
from app.models.scan_job import ScanCleanupTask
from app.services.scan_cleanup import process_pending_cleanup
from app.services.worker_supervisor import ScanWorker


@pytest_asyncio.fixture
async def cleanup_session_factory(
    test_database_url: str,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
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

    schema = "cleanup_concurrency_" + uuid.uuid4().hex
    created = False

    isolated_engine = engine.execution_options(
        schema_translate_map={None: schema}
    )

    try:
        async with engine.begin() as conn:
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

            await conn.execute(CreateSchema(schema))

        created = True

        async with isolated_engine.begin() as conn:
            await conn.run_sync(
                ScanCleanupTask.__table__.create  # type: ignore[attr-defined]  # Declarative model uses a concrete Table.
            )

        yield async_sessionmaker(
            isolated_engine,
            expire_on_commit=False,
        )

    finally:
        try:
            if created:
                async with engine.begin() as conn:
                    await conn.execute(
                        DropSchema(schema, cascade=True)
                    )
        finally:
            await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scenario",
    [
        "same_record",
        "different_record",
        "rollback_reclaim",
    ],
)
async def test_concurrent_cleanup_claims(
    cleanup_session_factory: async_sessionmaker[AsyncSession],
    scenario: str,
) -> None:
    factory = cleanup_session_factory

    first_id = uuid.uuid4()
    second_id = uuid.uuid4()

    now = datetime.now(UTC)

    async with factory() as db:
        db.add(
            ScanCleanupTask(
                job_id=first_id,
                container_id="mock-container-a",
                status="pending",
                attempts=0,
                next_attempt_at=(
                    now - timedelta(seconds=10)
                ),
            )
        )

        if scenario == "different_record":
            db.add(
                ScanCleanupTask(
                    job_id=second_id,
                    container_id="mock-container-b",
                    status="pending",
                    attempts=0,
                    next_attempt_at=(
                        now - timedelta(seconds=5)
                    ),
                )
            )

        await db.commit()

    entered = asyncio.Event()
    release = asyncio.Event()

    worker_a = AsyncMock(spec=ScanWorker)
    worker_b = AsyncMock(spec=ScanWorker)

    async def blocked_cleanup(*args: object, **kwargs: object) -> dict[str, str]:
        entered.set()
        await release.wait()

        return {
            "container": "removed",
            "rules": "removed",
        }

    worker_a.cleanup_job.side_effect = blocked_cleanup

    worker_b.cleanup_job.return_value = {
        "container": "removed",
        "rules": "removed",
    }

    async with factory() as db_a, factory() as db_b:
        task_a = asyncio.create_task(
            process_pending_cleanup(
                db_a,
                scan_worker=worker_a,
            )
        )

        try:
            await asyncio.wait_for(
                entered.wait(),
                timeout=5,
            )

            outcome_b = await asyncio.wait_for(
                process_pending_cleanup(
                    db_b,
                    scan_worker=worker_b,
                ),
                timeout=5,
            )

            if scenario == "different_record":
                assert outcome_b == "completed"

                worker_b.cleanup_job.assert_awaited_once_with(
                    str(second_id),
                    container_id="mock-container-b",
                )

            else:
                assert outcome_b == "no_pending_cleanup"
                worker_b.cleanup_job.assert_not_called()

            await db_b.commit()

            release.set()

            outcome_a = await asyncio.wait_for(
                task_a,
                timeout=5,
            )

            assert outcome_a == "completed"

            worker_a.cleanup_job.assert_awaited_once_with(
                str(first_id),
                container_id="mock-container-a",
            )

            if scenario == "rollback_reclaim":
                await db_a.rollback()
            else:
                await db_a.commit()

        finally:
            release.set()

            if not task_a.done():
                task_a.cancel()
                await asyncio.gather(
                    task_a,
                    return_exceptions=True,
                )

    async with factory() as db:
        first = await db.get(
            ScanCleanupTask,
            first_id,
        )

        if scenario == "rollback_reclaim":
            assert first.status == "pending"  # type: ignore[union-attr]  # Fixture inserted this row.
            assert first.attempts == 0  # type: ignore[union-attr]  # Fixture inserted this row.

            outcome = await process_pending_cleanup(
                db,
                scan_worker=worker_b,
            )

            assert outcome == "completed"

            await db.commit()
            await db.refresh(first)

            worker_b.cleanup_job.assert_awaited_once_with(
                str(first_id),
                container_id="mock-container-a",
            )

        assert first.status == "completed"  # type: ignore[union-attr]  # Fixture inserted this row.
        assert first.attempts == 1  # type: ignore[union-attr]  # Fixture inserted this row.

        if scenario == "different_record":
            second = await db.get(
                ScanCleanupTask,
                second_id,
            )

            assert second.status == "completed"  # type: ignore[union-attr]  # Fixture inserted this row.
            assert second.attempts == 1  # type: ignore[union-attr]  # Fixture inserted this row.
