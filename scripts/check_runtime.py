"""Offline smoke of trusted release files. Run only via package.py in an isolated child."""

import asyncio
import importlib
import io
import os
import re
import secrets
import sys
from pathlib import Path


def block_io(event, args):
    if event in {
        "socket.connect",
        "socket.bind",
        "socket.getaddrinfo",
        "subprocess.Popen",
    }:
        raise RuntimeError("Unexpected external operation")


async def smoke():
    # -I -S excludes the checkout, editable installs and user/system site packages.
    root = Path.cwd()
    deps = Path(sys.argv[1]).resolve(strict=True)
    sys.path[:0] = [str(root), str(deps)]
    sys.addaudithook(block_io)
    os.environ.update(
        APP_ENV="production",
        LOCAL_REPORT_WORKER="true",
        APP_SECRET_KEY=secrets.token_hex(32),
        SERVICE_AUTH_SECRET=secrets.token_hex(32),
        DATABASE_URL=f"postgresql+psycopg://fixture:{secrets.token_hex(32)}@127.0.0.1:1/fixture",
        REDIS_URL=f"redis://:{secrets.token_hex(32)}@127.0.0.1:1/0",
    )
    import httpx
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from app import release_policy
    from uvicorn.importer import import_from_string

    try:
        release = importlib.import_module("app.release")
    except ModuleNotFoundError as exc:
        if exc.name == "app.release":
            raise SystemExit(3) from None
        raise
    app = import_from_string("app.release:app")
    assert app is release.app and callable(release_policy.verify_storage)
    assert Path(release.__file__).resolve() == root / "app/release.py"
    sql = io.StringIO()
    config = Config("alembic.ini", output_buffer=sql)
    revisions = ScriptDirectory.from_config(config)
    assert Path(revisions.dir).resolve() == root / "migrations"
    head = revisions.get_current_head()
    assert head
    command.upgrade(config, "head", sql=True)
    assert head in sql.getvalue() and "CREATE TABLE" in sql.getvalue()

    # In-process ASGI requests only. No lifespan, worker, database or listening socket.
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://127.0.0.1",
        trust_env=False,
    ) as client:
        health = await client.get("/health")
        assert health.status_code == 200 and health.json()["status"] == "ok"
        assert (await client.get("/api/v1/unknown-fixture")).status_code == 404
        page = await client.get("/projects/fixture")
        assert page.status_code == 200
        assert page.content == (root / "dashboard/index.html").read_bytes()
        assets = set(re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.text))
        assert any(asset.endswith(".js") for asset in assets)
        assert any(asset.endswith(".css") for asset in assets)
        for asset in assets:
            response = await client.get(asset)
            assert response.status_code == 200 and response.content
            assert response.content == (root / "dashboard" / asset[1:]).read_bytes()


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site):
        raise SystemExit(2)
    asyncio.run(smoke())
