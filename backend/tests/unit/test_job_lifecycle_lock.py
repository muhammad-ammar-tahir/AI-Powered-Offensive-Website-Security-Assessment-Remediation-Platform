import uuid
from collections.abc import AsyncIterator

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

from app.core.config import get_settings
from app.services.job_lifecycle_lock import (
    JobLifecycleBusyError,
    acquire_job_lifecycle_lock,
    job_lifecycle_lock_key,
)


@pytest_asyncio.fixture
async def lock_session_factory(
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

        yield async_sessionmaker(
            engine,
            expire_on_commit=False,
        )

    finally:
        await engine.dispose()


def test_lifecycle_lock_key_is_deterministic() -> None:
    job_id = str(uuid.uuid4())

    first = job_lifecycle_lock_key(job_id)
    second = job_lifecycle_lock_key(job_id)

    assert first == second
    assert isinstance(first, int)
    assert -(2 ** 63) <= first < 2 ** 63


@pytest.mark.parametrize(
    "invalid_job_id",
    [
        "invalid-uuid",
        "",
        "ABCDEF12-3456-7890-ABCD-EF1234567890",
    ],
)
def test_lifecycle_lock_rejects_invalid_uuid(
    invalid_job_id: str,
) -> None:
    with pytest.raises(ValueError):
        job_lifecycle_lock_key(invalid_job_id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "release_method",
    ["commit", "rollback"],
)
async def test_lifecycle_lock_contention_and_release(
    lock_session_factory: async_sessionmaker[AsyncSession],
    release_method: str,
) -> None:
    factory = lock_session_factory
    job_id = str(uuid.uuid4())

    async with factory() as db_a, factory() as db_b:
        await acquire_job_lifecycle_lock(
            db_a, job_id
        )

        with pytest.raises(JobLifecycleBusyError):
            await acquire_job_lifecycle_lock(
                db_b, job_id
            )

        await db_b.rollback()

        if release_method == "commit":
            await db_a.commit()
        else:
            await db_a.rollback()

        await acquire_job_lifecycle_lock(
            db_b, job_id
        )

        await db_b.rollback()


@pytest.mark.asyncio
async def test_independent_job_lifecycle_locks(
    lock_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    factory = lock_session_factory

    first_id = str(uuid.uuid4())
    second_id = str(uuid.uuid4())

    assert first_id != second_id

    assert (
        job_lifecycle_lock_key(first_id)
        != job_lifecycle_lock_key(second_id)
    )

    async with factory() as db_a, factory() as db_b:
        await acquire_job_lifecycle_lock(
            db_a, first_id
        )

        await acquire_job_lifecycle_lock(
            db_b, second_id
        )

        with pytest.raises(JobLifecycleBusyError):
            await acquire_job_lifecycle_lock(
                db_b, first_id
            )

        await db_b.rollback()
        await db_a.rollback()
