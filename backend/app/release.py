"""Single-origin entry point for the compiled local dashboard."""

from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.main import app

DIST = Path(__file__).resolve().parents[1] / "dashboard"
app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
async def dashboard(path: str) -> FileResponse:
    if path == "favicon.svg":
        return FileResponse(DIST / path)
    if path.split("/", 1)[0] in {"api", "assets", "ws"} or "." in path:
        raise HTTPException(status_code=404)
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
