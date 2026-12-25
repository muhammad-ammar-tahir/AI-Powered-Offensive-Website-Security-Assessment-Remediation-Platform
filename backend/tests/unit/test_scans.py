import asyncio
import uuid
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.routers.projects import get_project_service
from app.core.rate_limit import reset_rate_limiter
from app.core.security import password_hash
from app.db.session import get_db
from app.main import app
from app.models import AuthorizedScope, Base, User
from app.models.enums import UserRole
from app.services.projects import ProjectService
from app.services.scope_validation import ScopeValidationService
from tests.unit.test_projects import DRAFT, SETTINGS
from tests.unit.test_projects import access_project as access_project
from tests.unit.test_projects import projects_env as projects_env


def _mock_dns_resolver(_hostname: str) -> list[str]:
    return ["93.184.216.34"]


@pytest_asyncio.fixture
async def scans_env(test_database_url: str) -> AsyncGenerator[AsyncClient]:
    database_url = test_database_url
    test_schema = f"test_scans_{uuid.uuid4().hex[:12]}"

    sync_engine = create_engine(database_url)
    with sync_engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{test_schema}"'))
    sync_engine.dispose()

    async_engine = create_async_engine(
        database_url,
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

    hashed_pw = password_hash("devpassword")
    async with session_factory() as session:
        await session.execute(text(f'SET search_path TO "{test_schema}"'))
        session.add_all(
            [
                User(
                    email="head@local",
                    name="Head User",
                    password_hash=hashed_pw,
                    role=UserRole.HEAD,
                    is_active=True,
                ),
                User(
                    email="dev@local",
                    name="Developer User",
                    password_hash=hashed_pw,
                    role=UserRole.DEVELOPER,
                    is_active=True,
                ),
            ]
        )
        await session.commit()

    async def _override_get_db() -> AsyncGenerator[AsyncSession]:
        async with session_factory() as session:
            await session.execute(text(f'SET search_path TO "{test_schema}"'))
            yield session

    def _override_project_service() -> ProjectService:
        return ProjectService(validator=ScopeValidationService(resolver=_mock_dns_resolver))

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_project_service] = _override_project_service
    reset_rate_limiter()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client

    app.dependency_overrides.clear()
    await async_engine.dispose()
    cleanup_engine = create_engine(database_url)
    with cleanup_engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{test_schema}" CASCADE'))
    cleanup_engine.dispose()


async def _login(client: AsyncClient, email: str) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "devpassword", "rememberDevice": False},
    )
    assert resp.status_code == 200
    return resp.cookies["csrf"]


@pytest.mark.asyncio
async def test_scan_launch_guards_and_cancel_lifecycle(
    scans_env: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = scans_env
    cleanup = AsyncMock(side_effect=TimeoutError("fixture cleanup unavailable"))
    monkeypatch.setattr("app.services.scans.ScanWorker.cleanup_job", cleanup)
    mock_delay = MagicMock()
    monkeypatch.setattr("app.services.scans.run_scan.delay", mock_delay)

    csrf = await _login(client, "head@local")
    headers = {"X-CSRF-Token": csrf}

    # Create project
    proj_resp = await client.post(
        "/api/v1/projects",
        json={"name": "Scan Target", "url": "https://scan.invalid", "environment": "staging"},
        headers=headers,
    )
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    passive_payload = {
        "depth": "blackbox",
        "profile": "passive",
        "modules": ["httpx"],
        "concurrency": 2,
        "durationSeconds": 600,
        "rateLimit": 10,
        "acknowledgeRisk": False,
        "execution_mode": "orchestration_test",
    }

    # 1. Launch without scope approval -> 403
    no_scope_resp = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json=passive_payload,
        headers=headers,
    )
    assert no_scope_resp.status_code == 403

    # Approve scope
    await client.put(
        f"/api/v1/projects/{project_id}/scope",
        json={"domains": ["scan.invalid"], "cidrs": [], "ports": [443], "paths": ["/"]},
        headers=headers,
    )
    app_resp = await client.post(f"/api/v1/projects/{project_id}/scope/approve", headers=headers)
    assert app_resp.status_code == 200

    # 2. Launch without scan_config -> 422
    no_cfg_resp = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json=passive_payload,
        headers=headers,
    )
    assert no_cfg_resp.status_code == 422

    # Save scan_config
    cfg_resp = await client.put(
        f"/api/v1/projects/{project_id}/scan-config",
        json={
            "depth": "blackbox",
            "profile": "passive",
            "modules": ["httpx"],
            "concurrency": 2,
            "durationSeconds": 600,
            "rateLimit": 10,
        },
        headers=headers,
    )
    assert cfg_resp.status_code == 200

    # 3. Risky launch (deep or active) without X-Confirm-Risky + acknowledgeRisk -> 422
    risky_payload = {
        **passive_payload,
        "depth": "deep",
        "profile": "active",
        "acknowledgeRisk": False,
        "execution_mode": "orchestration_test",
    }
    risky_no_confirm = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json=risky_payload,
        headers=headers,
    )
    assert risky_no_confirm.status_code == 422

    risky_no_header = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json={**risky_payload, "acknowledgeRisk": True},
        headers=headers,
    )
    assert risky_no_header.status_code == 422

    # 4. Risky launch with X-Confirm-Risky: yes and acknowledgeRisk: true -> 201
    risky_ok = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json={**risky_payload, "acknowledgeRisk": True},
        headers={**headers, "X-Confirm-Risky": "yes"},
    )
    assert risky_ok.status_code == 201
    body = risky_ok.json()
    job_id = body["job_id"]
    assert body["status"] == "queued"
    mock_delay.assert_called_once_with(job_id)

    # 5. List project scans & get scan detail
    list_resp = await client.get(f"/api/v1/projects/{project_id}/scans")
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    detail_resp = await client.get(f"/api/v1/scans/{job_id}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["job"]["status"] == "queued"

    # 6. Cancel transitions queued -> aborted, and a retry has no additional effects
    cancel_resp = await client.post(f"/api/v1/scans/{job_id}/cancel", headers=headers)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "aborted"

    detail_after = await client.get(f"/api/v1/scans/{job_id}")
    assert detail_after.status_code == 200
    assert detail_after.json()["events_total"] >= 1

    cancel_again = await client.post(f"/api/v1/scans/{job_id}/cancel", headers=headers)
    assert cancel_again.status_code == 200
    assert cancel_again.json() == cancel_resp.json()
    assert cancel_again.json()["cleanup_status"] == "completed"
    assert (await client.get(f"/api/v1/scans/{job_id}")).json() == detail_after.json()
    cleanup.assert_not_called()

    # 7. Developer cannot launch or cancel scans -> 403
    dev_csrf = await _login(client, "dev@local")
    dev_launch = await client.post(
        f"/api/v1/projects/{project_id}/scans",
        json=passive_payload,
        headers={"X-CSRF-Token": dev_csrf},
    )
    assert dev_launch.status_code == 403

    mock_delay.assert_called_once_with(job_id)


@pytest.fixture
def fake_queue(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    queue = MagicMock()
    monkeypatch.setattr("app.services.scans.run_scan.delay", queue)
    monkeypatch.setattr("app.services.scans.ScanWorker.cleanup_job", AsyncMock())
    return queue


@pytest.mark.asyncio
async def test_policy_denials_never_enqueue(
    access_project: tuple[AsyncClient, dict[str, User], str],
    fake_queue: MagicMock,
) -> None:
    client, _, path = access_project
    assert (await client.put(path + "/scan-config", json=SETTINGS)).status_code == 200
    body = {**SETTINGS, "execution_mode": "simulation"}
    invalid: list[dict[str, object]] = [
        {"execution_mode": "real"},
        {"depth": "deep"},
        {"profile": "active"},
        {"profile": "active", "acknowledgeRisk": "yes"},
        {"modules": ["unknown"]},
        {"modules": ["httpx", "httpx"]},
        {"concurrency": 5},
        {"concurrency": 21},
        {"rateLimit": 201},
        {"durationSeconds": 299},
        {"durationSeconds": 28801},
        {"concurrency": True},
    ]
    for change in invalid:
        denied = await client.post(
            path + "/scans", json={**body, **change}, headers={"X-Confirm-Risky": "yes"}
        )
        assert denied.status_code == 422, change
        fake_queue.assert_not_called()
    assert (await client.put(path + "/scope", json=DRAFT)).status_code == 200
    assert (await client.post(path + "/scans", json=body)).status_code == 403
    assert (await client.get(path + "/scans")).json()["total"] == 0
    client.cookies.clear()
    assert (await client.get(path + "/scans")).status_code == 401
    assert (await client.post(path + "/scans", json=body)).status_code == 403
    fake_queue.assert_not_called()


@pytest.mark.asyncio
async def test_duplicate_and_member_permissions(
    access_project: tuple[AsyncClient, dict[str, User], str],
    fake_queue: MagicMock,
) -> None:
    client, users, path = access_project
    assert (await client.put(path + "/scan-config", json=SETTINGS)).status_code == 200
    body = {**SETTINGS, "execution_mode": "simulation"}
    responses = await asyncio.gather(*(client.post(path + "/scans", json=body) for _ in range(2)))
    assert sorted(r.status_code for r in responses) == [201, 409]
    key = next(r.json()["job_id"] for r in responses if r.status_code == 201)
    fake_queue.assert_called_once_with(key)
    for extra in ({"concurrency": 4}, {"modules": ["testssl", "httpx"]}):
        assert (await client.post(path + "/scans", json={**body, **extra})).status_code == 409
    fake_queue.assert_called_once_with(key)
    job_path = f"/api/v1/scans/{key}"
    for role in ("owner", "member", "other"):
        client.headers["X-CSRF-Token"] = await _login(client, users[role].email)
        expected = 403 if role == "other" else 200
        assert (await client.get(job_path)).status_code == expected
        assert (await client.get(path + "/scans")).status_code == expected
        assert (await client.get("/api/v1/scans")).json()["total"] == int(role != "other")
        assert (await client.post(path + "/scans", json=body)).status_code == 403
        assert (await client.post(job_path + "/cancel")).status_code == 403
        fake_queue.assert_called_once_with(key)
    client.headers["X-CSRF-Token"] = await _login(client, users["head"].email)
    assert (await client.get(job_path)).json()["job"]["status"] == "queued"
    cancels = await asyncio.gather(*(client.post(job_path + "/cancel") for _ in range(2)))
    assert [r.status_code for r in cancels] == [200, 200]
    assert cancels[0].json() == cancels[1].json()
    detail = (await client.get(job_path)).json()
    assert detail["job"]["status"] == "aborted"
    assert detail["job"]["cleanup_status"] == "completed"
    assert detail["events_total"] == 1
    fake_queue.assert_called_once_with(key)


@pytest.mark.asyncio
async def test_stale_fingerprint_and_queue_failure(
    access_project: tuple[AsyncClient, dict[str, User], str],
    projects_env: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
    fake_queue: MagicMock,
) -> None:
    client, _, path = access_project
    _, factory = projects_env
    body = {**SETTINGS, "execution_mode": "simulation"}
    assert (await client.put(path + "/scan-config", json=SETTINGS)).status_code == 200
    async with factory() as db:
        await db.execute(
            update(AuthorizedScope)
            .where(AuthorizedScope.project_id == uuid.UUID(path.split("/")[-1]))
            .values(approved_url_fingerprint="0" * 64)
        )
        await db.commit()
    assert (await client.post(path + "/scans", json=body)).status_code == 409
    fake_queue.assert_not_called()
    assert (await client.post(path + "/scope/approve")).status_code == 200
    marker = uuid.uuid4().hex
    fake_queue.side_effect = RuntimeError(marker)
    response = await client.post(path + "/scans", json=body)
    assert response.status_code == 503 and marker not in response.text
    jobs = await client.get(path + "/scans")
    assert jobs.json()["total"] == 1 and marker not in jobs.text
    job = jobs.json()["items"][0]
    fake_queue.assert_called_once_with(job["id"])
    assert job["status"] == "failed" and job["cleanup_status"] == "completed"
    route = "/api/v1/scans/" + job["id"]
    assert (await client.post(route + "/cancel")).status_code == 409
    detail = await client.get(route)
    assert detail.json()["job"] == job and marker not in detail.text
