"""Only invoked by --r2 on tmpfs and an isolated Redis instance."""

import asyncio
import os
import re
import subprocess
import sys
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Project, User
from tests.test_scan_honesty import honesty_env as honesty_env


@pytest.mark.asyncio
async def test_celery_report(
    honesty_env: tuple[AsyncClient, async_sessionmaker[AsyncSession], Project, User],
) -> None:
    client, sessions, project, _ = honesty_env
    async with sessions() as db:
        schema = await db.scalar(text("SELECT current_schema()"))
    assert isinstance(schema, str) and re.fullmatch("test_honesty_[0-9a-f]{12}", schema)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "app.workers.celery_app:celery_app",
            "worker",
            "--concurrency=1",
            "--pool=solo",
            "--without-gossip",
            "--without-mingle",
            "-n",
            f"report_{uuid.uuid4().hex}@localhost",
        ],
        env={**os.environ, "PGOPTIONS": f"-c search_path={schema}"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
    )
    try:
        base = f"/api/v1/projects/{project.id}"
        headers = {"X-CSRF-Token": client.cookies["csrf"]}
        saved = await client.post(
            base + "/report-imports",
            headers=headers,
            json={
                "SchemaVersion": 2,
                "Results": [
                    {
                        "Type": "npm",
                        "Packages": [{"Name": "demo", "Version": "1"}],
                        "Vulnerabilities": [
                            {
                                "VulnerabilityID": "CVE-2026-1000",
                                "PkgName": "demo",
                                "InstalledVersion": "1",
                                "Severity": "HIGH",
                            }
                        ],
                    }
                ],
            },
        )
        assert saved.status_code == 200
        result = await client.post(
            base + "/reports",
            headers=headers,
            json={"type": "executive", "request_key": str(uuid.uuid4())},
        )
        assert result.status_code == 202
        path = base + "/reports/" + result.json()["id"]
        for _ in range(100):
            assert proc.poll() is None
            status = (await client.get(path)).json()["status"]
            if status in ("ready", "failed"):
                break
            await asyncio.sleep(0.25)
        assert status == "ready"
        doc = (await client.get(path + "/download?format=json")).json()
        assert len(doc["groups"]) == 1 and doc["view"] == "executive"
        assert (await client.get(path + "/download?format=pdf")).content.startswith(b"%PDF")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
