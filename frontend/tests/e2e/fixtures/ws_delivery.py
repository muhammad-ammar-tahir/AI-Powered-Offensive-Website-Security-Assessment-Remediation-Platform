"""Loopback WebSocket fixture for a single running job. No scanner or HTTP API."""

import asyncio
import json
import sys
from datetime import UTC, datetime

from websockets.asyncio.server import ServerConnection, serve


async def main(job_id: str) -> None:
    async def send_log(socket: ServerConnection) -> None:
        if socket.request is None or socket.request.path != f"/api/v1/ws/scans/{job_id}":
            await socket.close(1008)
            return
        now = datetime.now(UTC).isoformat()
        await socket.send(json.dumps({
            "event_id": job_id, "job_id": job_id, "type": "scan.log",
            "status": "running", "created_at": now, "ts": now,
            "payload": {
                "jobId": job_id, "timestamp": now, "scanner": "fixture",
                "level": "info", "message": f"Socket delivery {job_id}",
            },
        }))
        await socket.wait_closed()

    async with serve(send_log, "127.0.0.1", 0) as server:
        print(server.sockets[0].getsockname()[1], flush=True)
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
