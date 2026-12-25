"""L6. Run with the extracted package interpreter, outside the source checkout."""

import asyncio
import json
import os
import platform
import secrets
import socket
import subprocess
import sys
from uuid import UUID


async def probe() -> None:
    import httpx
    import uvicorn
    from app.release import app
    from app.services.report_exports import generate
    from app.services.report_import import parse_fixture

    print(
        platform.freedesktop_os_release()["PRETTY_NAME"],
        platform.machine(),
        "Python",
        platform.python_version(),
        "Uvicorn",
        uvicorn.__version__,
    )
    fixture = b'{"version":1,"observations":[{"rule":"missing_label","component":"api","severity":"low"}]}'
    parsed = parse_fixture(fixture, project_id=UUID(int=42), actor_id=UUID(int=1))
    assert len(parsed.observations) == 1 and parsed.provenance.synthetic
    assert not parsed.eligible_for_metrics and parsed.coverage == "unavailable"
    # Independent sanitized R1 snapshot. No database or queue in this userspace check.
    outputs = generate(sys.argv[1].encode())
    doc = json.loads(outputs["json"])
    assert doc["synthetic"] and doc["partial"] and len(doc["groups"]) == 2
    assert sorted(len(group["records"]) for group in doc["groups"]) == [1, 2]
    assert outputs["pdf"].startswith(b"%PDF-") and b"2 groups" in outputs["html"]
    assert len(json.loads(outputs["sarif"])["runs"][0]["results"]) == 2
    print("PASS one offline fixture observation and four in-memory snapshot formats")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.listen()
        origin = f"http://127.0.0.1:{port}"
        url = (
            await asyncio.to_thread(
                subprocess.check_output,
                ["aegis", "--release", "--port", str(port), "dashboard"],
                text=True,
                timeout=10,
            )
        ).strip()
        assert url == origin + "/dashboard"
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="critical", proxy_headers=False)
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(15):
                while not server.started:
                    if task.done():
                        raise RuntimeError("Packaged server failed to start")
                    await asyncio.sleep(0.05)
                async with httpx.AsyncClient(trust_env=False, timeout=3) as client:
                    response = await client.get(url)
                    assert (
                        response.status_code == 200
                        and "text/html" in response.headers["content-type"]
                    )
                    assert "/assets/" in response.text
                    assert (await client.get(origin + "/health")).status_code == 200
                    missing = await client.get(origin + "/api/v1/missing")
                    assert (
                        missing.status_code == 404
                        and "json" in missing.headers["content-type"]
                    )
                    print(
                        "PASS headless CLI URL, loopback dashboard, health and API 404"
                    )
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=5)


if __name__ == "__main__":
    os.environ.update(
        APP_ENV="production",
        LOCAL_REPORT_WORKER="false",
        SUPERVISOR_URL="",
        FIREWALL_URL="",
        DATABASE_URL=f"postgresql+psycopg://fixture:{secrets.token_hex()}@127.0.0.1:1/unused",
        REDIS_URL=f"redis://:{secrets.token_hex()}@127.0.0.1:1/0",
        SERVICE_AUTH_SECRET=secrets.token_hex(),
        APP_SECRET_KEY=secrets.token_hex(),
    )
    asyncio.run(probe())
