import uuid
from pathlib import Path

import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Base, Project
from app.models.enums import ProjectStatus


def _get_test_database_url() -> str:
    env_test_path = Path(__file__).resolve().parent.parent / ".env.test"
    values = dotenv_values(env_test_path)
    url = values.get("DATABASE_URL")
    if not url:
        raise RuntimeError(f"DATABASE_URL must be set in {env_test_path}")
    return url


@pytest.mark.asyncio
async def test_db_smoke_create_insert_read_drop_schema() -> None:
    """Create tables in an isolated test schema, insert + read a Project, then drop schema."""
    database_url = _get_test_database_url()
    test_schema = f"test_smoke_{uuid.uuid4().hex[:12]}"

    sync_engine = create_engine(database_url)
    with sync_engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{test_schema}"'))
    sync_engine.dispose()

    async_engine = create_async_engine(
        database_url,
        execution_options={"schema_translate_map": {None: test_schema}},
    )
    try:
        async with async_engine.begin() as conn:
            await conn.execute(text(f'SET search_path TO "{test_schema}"'))
            await conn.run_sync(Base.metadata.create_all)

        session_factory = async_sessionmaker(
            bind=async_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        async with session_factory() as session:
            await session.execute(text(f'SET search_path TO "{test_schema}"'))
            project = Project(
                name="Smoke Test Project",
                url="https://smoke.example.com",
                environment="staging",
                status=ProjectStatus.ACTIVE,
                scope_summary="smoke.example.com",
            )
            session.add(project)
            await session.commit()

            result = await session.execute(select(Project).where(Project.id == project.id))
            fetched = result.scalar_one()
            assert fetched.name == "Smoke Test Project"
            assert fetched.url == "https://smoke.example.com"
            assert fetched.status == ProjectStatus.ACTIVE
    finally:
        await async_engine.dispose()
        cleanup_engine = create_engine(database_url)
        with cleanup_engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{test_schema}" CASCADE'))
        cleanup_engine.dispose()
