"""Loopback WebSocket fixture for a single running job. No scanner or HTTP API."""

import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime

from websockets.asyncio.server import ServerConnection, serve


async def main(job_id: str) -> None:
    def event(message: str) -> str:
        now = datetime.now(UTC).isoformat()
        return json.dumps({
            "event_id": str(uuid.uuid4()), "job_id": job_id, "type": "scan.log",
            "status": "running", "created_at": now, "ts": now,
            "payload": {
                "jobId": job_id, "timestamp": now, "scanner": "fixture",
                "level": "info", "message": message,
            },
        })

    replay = event(f"Socket delivery {job_id}")
    connections = 0

    async def send_log(socket: ServerConnection) -> None:
        nonlocal connections
        if socket.request is None or socket.request.path != f"/api/v1/ws/scans/{job_id}":
            await socket.close(1008)
            return
        connections += 1
        number = connections
        await socket.send(json.dumps({"type": "ping"}))
        if json.loads(await asyncio.wait_for(socket.recv(), 3)) != {"type": "pong"}:
            await socket.close(1008)
            return
        await socket.send(replay)
        if number == 2:
            await socket.send(event(f"Reconnected {job_id}"))
        # Playwright releases each connection only after observing the DOM.
        command = await asyncio.wait_for(asyncio.to_thread(sys.stdin.readline), 10)
        await socket.close(1012 if command.strip() == "restart" else 4401)

    async with serve(send_log, "127.0.0.1", 0) as server:
        print(server.sockets[0].getsockname()[1], flush=True)
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
