import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.rate_limit import reset_rate_limiter
from app.core.security import password_hash
from app.db.session import get_db
from app.main import app
from app.models import AuthorizedScope, Base, Project, ScanJob, ScanProfile, User
from app.models.enums import (
    ProjectStatus,
    ScanDepth,
    ScanExecutionMode,
    ScanProfileName,
    ScanStatus,
    UserRole,
)
from app.models.finding import Finding
from app.services.projects import url_fingerprint
from app.services.worker_supervisor import ScanWorker
from app.workers.tasks import _execute_scan


@pytest_asyncio.fixture
async def honesty_env(
    test_database_url: str,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession], Project, User]]:
    test_schema = f"test_honesty_{uuid.uuid4().hex[:12]}"
    sync_engine = create_engine(test_database_url)
    with sync_engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{test_schema}"'))
    sync_engine.dispose()

    previous_override = app.dependency_overrides.get(get_db)
    async_engine = None

    try:
        async_engine = create_async_engine(
            test_database_url,
            execution_options={"schema_translate_map": {None: test_schema}},
        )
        async with async_engine.begin() as async_conn:
            await async_conn.execute(text(f'SET search_path TO "{test_schema}"'))
            await async_conn.run_sync(Base.metadata.create_all)

        session_factory = async_sessionmaker(
            bind=async_engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autocommit=False,
            autoflush=False,
        )

        async def override_get_db() -> AsyncGenerator[AsyncSession]:
            async with session_factory() as session:
                await session.execute(text(f'SET search_path TO "{test_schema}"'))
                yield session

        app.dependency_overrides[get_db] = override_get_db
        reset_rate_limiter()

        async with session_factory() as db:
            await db.execute(text(f'SET search_path TO "{test_schema}"'))
            head_user = User(
                email="head-honest@local",
                name="Head Honest",
                password_hash=password_hash("StrongPass123!"),
                role=UserRole.HEAD,
            )
            db.add(head_user)
            await db.flush()

            project = Project(
                name="Honesty Target",
                url="https://honesty.example.com",
                environment="staging",
                status=ProjectStatus.ACTIVE,
                owner_id=head_user.id,
            )
            db.add(project)
            await db.flush()

            scope = AuthorizedScope(
                project_id=project.id,
                domains=["honesty.example.com"],
                cidrs=["93.184.216.0/24"],
                ports=[443],
                paths=["/"],
                allow_private=False,
                revision=1,
                approved=True,
                approved_by=head_user.id,
                approved_at=datetime.now(UTC),
                approved_url_fingerprint=url_fingerprint(project.url),
            )
            profile = ScanProfile(
                project_id=project.id,
                depth=ScanDepth.BLACKBOX,
                name=ScanProfileName.PASSIVE,
                modules=["httpx"],
                concurrency=2,
                duration_seconds=300,
                rate_limit=10,
            )
            db.add_all([scope, profile])
            await db.commit()

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            login_resp = await client.post(
                "/api/v1/auth/login",
                json={
                    "email": "head-honest@local",
                    "password": "StrongPass123!",
                    "rememberDevice": False,
                },
            )
            assert login_resp.status_code == 200
            yield client, session_factory, project, head_user

    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override

        try:
            if async_engine is not None:
                await async_engine.dispose()
        finally:
            cleanup_engine = create_engine(test_database_url)
            try:
                with cleanup_engine.begin() as conn:
                    conn.execute(
                        text(f'DROP SCHEMA IF EXISTS "{test_schema}" CASCADE')
                    )
            finally:
                cleanup_engine.dispose()


@pytest.mark.asyncio
async def test_orchestration_test_scan_has_0_findings_and_label(
    honesty_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], Project, User],
) -> None:
    _client, session_factory, project, user = honesty_env

    async with session_factory() as db:
        job = ScanJob(
            project_id=project.id,
            created_by=user.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            execution_mode=ScanExecutionMode.ORCHESTRATION_TEST,
            status=ScanStatus.QUEUED,
            stage="queued",
            progress=0,
        )
        db.add(job)
        await db.commit()
        job_id = str(job.id)

    mock_worker = AsyncMock(spec=ScanWorker)
    mock_worker.spawn.return_value = {"container_id": "ctr-orch-1", "status": "created"}
    mock_worker.cleanup_job.return_value = {"container": "removed", "rules": "removed"}

    res = await _execute_scan(
        job_id,
        session_factory=session_factory,
        scan_worker=mock_worker,
        heartbeat_interval=0.05,
    )
    assert res["status"] == "completed"

    async with session_factory() as db:
        row = (
            await db.execute(select(ScanJob).where(ScanJob.id == uuid.UUID(job_id)))
        ).scalar_one()
        assert row.execution_mode == ScanExecutionMode.ORCHESTRATION_TEST
        assert row.result_summary is not None
        assert row.result_summary["mode"] == "orchestration_test"
        assert row.result_summary["findings_count"] == 0
        assert row.result_summary["is_security_assessment"] is False
        assert row.result_summary["result_label"] == "orchestration_test_succeeded"
        assert row.status == ScanStatus.COMPLETED

        finding_count = await db.scalar(
            select(func.count())
            .select_from(Finding)
            .where(Finding.project_id == project.id)
        )
        assert finding_count == 0



@pytest.mark.asyncio
async def test_simulation_scan_not_marked_as_security_assessment(
    honesty_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], Project, User],
) -> None:
    _client, session_factory, project, user = honesty_env

    async with session_factory() as db:
        job = ScanJob(
            project_id=project.id,
            created_by=user.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            execution_mode=ScanExecutionMode.SIMULATION,
            status=ScanStatus.QUEUED,
            stage="queued",
            progress=0,
        )
        db.add(job)
        await db.commit()
        job_id = str(job.id)

    mock_worker = AsyncMock(spec=ScanWorker)
    mock_worker.spawn.return_value = {"container_id": "ctr-sim-1", "status": "created"}
    mock_worker.cleanup_job.return_value = {"container": "removed", "rules": "removed"}

    res = await _execute_scan(
        job_id,
        session_factory=session_factory,
        scan_worker=mock_worker,
        heartbeat_interval=0.05,
    )
    assert res["status"] == "completed"

    async with session_factory() as db:
        row = (
            await db.execute(select(ScanJob).where(ScanJob.id == uuid.UUID(job_id)))
        ).scalar_one()
        assert row.execution_mode == ScanExecutionMode.SIMULATION
        assert row.result_summary is not None
        assert row.result_summary["is_security_assessment"] is False
        assert row.result_summary["result_label"] == "simulation_no_findings"
        assert row.result_summary["mode"] == "simulation"
        assert row.result_summary["findings_count"] == 0
        assert row.status == ScanStatus.COMPLETED

        finding_count = await db.scalar(
            select(func.count())
            .select_from(Finding)
            .where(Finding.project_id == project.id)
        )
        assert finding_count == 0



@pytest.mark.asyncio
async def test_real_scan_rejected_when_no_backend_registered(
    honesty_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], Project, User],
) -> None:
    client, session_factory, project, user = honesty_env
    csrf = client.cookies.get("csrf") or ""

    resp = await client.post(
        f"/api/v1/projects/{project.id}/scans",
        headers={"X-CSRF-Token": csrf},
        json={
            "depth": "blackbox",
            "profile": "passive",
            "modules": ["httpx"],
            "concurrency": 2,
            "durationSeconds": 300,
            "rateLimit": 10,
            "acknowledgeRisk": False,
            "execution_mode": "real",
        },
    )
    assert resp.status_code == 422
    assert resp.json()["detail"] == (
        "Real scanner backend is not registered yet; "
        "use 'orchestration_test' or 'simulation'"
    )

    # Also prove worker refuses to run real mode if a row ever reaches it
    async with session_factory() as db:
        job = ScanJob(
            project_id=project.id,
            created_by=user.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            execution_mode=ScanExecutionMode.REAL,
            status=ScanStatus.QUEUED,
            stage="queued",
            progress=0,
        )
        db.add(job)
        await db.commit()
        job_id = str(job.id)

    mock_worker = AsyncMock(spec=ScanWorker)
    res = await _execute_scan(
        job_id,
        session_factory=session_factory,
        scan_worker=mock_worker,
        heartbeat_interval=0.05,
    )
    assert res["status"] == "failed"
    assert "NotImplementedError" in res["error"]
    mock_worker.spawn.assert_not_called()
    assert "Real scanner backend is not registered yet" in res["error"]

    async with session_factory() as db:
        row = (
            await db.execute(
                select(ScanJob).where(ScanJob.id == uuid.UUID(job_id))
            )
        ).scalar_one()
        assert row.status == ScanStatus.FAILED
        assert row.result_summary is not None
        assert row.result_summary["is_security_assessment"] is False
        assert row.result_summary["findings_count"] == 0

        finding_count = await db.scalar(
            select(func.count())
            .select_from(Finding)
            .where(Finding.project_id == project.id)
        )
        assert finding_count == 0


@pytest.mark.asyncio
async def test_api_returns_execution_mode_in_response(
    honesty_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], Project, User],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _session_factory, project, _user = honesty_env
    csrf = client.cookies.get("csrf") or ""
    monkeypatch.setattr("app.services.scans.run_scan.delay", lambda _job_id: None)

    launch_resp = await client.post(
        f"/api/v1/projects/{project.id}/scans",
        headers={"X-CSRF-Token": csrf},
        json={
            "depth": "blackbox",
            "profile": "passive",
            "modules": ["httpx"],
            "concurrency": 2,
            "durationSeconds": 300,
            "rateLimit": 10,
            "acknowledgeRisk": False,
            "execution_mode": "orchestration_test",
        },
    )
    assert launch_resp.status_code == 201
    launch_body = launch_resp.json()
    assert launch_body["execution_mode"] == "orchestration_test"
    job_id = launch_body["job_id"]

    detail_resp = await client.get(f"/api/v1/scans/{job_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["job"]["execution_mode"] == "orchestration_test"

    list_resp = await client.get("/api/v1/scans")
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert any(
        item["id"] == job_id and item["execution_mode"] == "orchestration_test"
        for item in items
    )


@pytest.mark.asyncio
async def test_dashboard_endpoint_does_not_count_simulation_as_real(
    honesty_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], Project, User],
) -> None:
    client, session_factory, project, user = honesty_env

    async with session_factory() as db:
        sim_job = ScanJob(
            project_id=project.id,
            created_by=user.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            execution_mode=ScanExecutionMode.SIMULATION,
            status=ScanStatus.COMPLETED,
            stage="completed",
            progress=100,
        )
        orch_job = ScanJob(
            project_id=project.id,
            created_by=user.id,
            depth=ScanDepth.BLACKBOX,
            profile=ScanProfileName.PASSIVE,
            execution_mode=ScanExecutionMode.ORCHESTRATION_TEST,
            status=ScanStatus.COMPLETED,
            stage="completed",
            progress=100,
        )
        db.add_all([sim_job, orch_job])
        await db.commit()

    resp = await client.get("/api/v1/dashboard/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert body["real_completed_scans"] == 0
    assert body["simulation_completed_scans"] >= 1
    assert body["orchestration_test_completed_scans"] >= 1
