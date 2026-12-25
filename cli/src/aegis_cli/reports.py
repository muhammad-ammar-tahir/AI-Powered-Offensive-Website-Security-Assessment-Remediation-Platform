"""Download only server-authorized artifacts to new private files."""

import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Annotated
from uuid import UUID

import httpx
import typer

from .findings import session_token

app = typer.Typer(
    help="Private project reports. Supply a session on stdin or at the hidden prompt."
)


class Format(StrEnum):
    PDF = "pdf"
    JSON = "json"
    SARIF = "sarif"
    HTML = "html"


MEDIA = {
    "pdf": "application/pdf",
    "json": "application/json",
    "sarif": "application/sarif+json",
    "html": "text/html",
}


def _read(
    ctx: typer.Context, project: UUID, suffix: str, params: dict, media: str
) -> bytes:
    url = (
        f"http://127.0.0.1:{ctx.obj or 8000}/api/v1/projects/{project}/reports{suffix}"
    )
    try:
        with httpx.stream(
            "GET",
            url,
            params=params,
            cookies={"session": session_token()},
            follow_redirects=False,
            trust_env=False,
            timeout=10,
        ) as response:
            if response.status_code != 200:
                typer.echo(
                    f"Report unavailable (HTTP {response.status_code}). Check access, status and expiry.",
                    err=True,
                )
                raise typer.Exit(
                    3 if response.status_code in (401, 403, 404, 410) else 4
                )
            if response.headers.get("content-type", "").split(";")[0] != media:
                raise ValueError
            data = bytearray()
            for chunk in response.iter_bytes(65536):
                if len(data) + len(chunk) > 4194304:
                    raise ValueError
                data.extend(chunk)
            if not data:
                raise ValueError
            return bytes(data)
    except httpx.HTTPError, ValueError:
        typer.echo("Invalid or unavailable local report response.", err=True)
        raise typer.Exit(4) from None


@app.command("list")
def list_reports(
    ctx: typer.Context,
    project: UUID,
    offset: Annotated[int, typer.Option(min=0)] = 0,
    limit: Annotated[int, typer.Option(min=1, max=100)] = 50,
):
    """List unexpired reports, newest first, as JSON."""
    raw = _read(
        ctx, project, "", {"offset": offset, "limit": limit}, "application/json"
    )
    try:
        rows = json.loads(raw)
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError
        public = []
        for row in rows:
            if row["project_id"] != str(project) or str(UUID(row["id"])) != row["id"]:
                raise ValueError
            public.append(
                {
                    k: row[k]
                    for k in (
                        "id",
                        "project_id",
                        "type",
                        "status",
                        "progress",
                        "formats",
                        "created_at",
                        "expires_at",
                    )
                }
            )
    except ValueError, KeyError, TypeError, AttributeError:
        typer.echo("Invalid project report list.", err=True)
        raise typer.Exit(4) from None
    typer.echo(json.dumps(public))


@app.command()
def export(
    ctx: typer.Context,
    project: UUID,
    report: UUID,
    output: Annotated[Path, typer.Option("--output", "-o")],
    format: Format = Format.PDF,
):
    """Export a ready artifact. Existing files are never overwritten."""
    data = _read(
        ctx, project, f"/{report}/download", {"format": format.value}, MEDIA[format]
    )
    try:
        with open(
            output, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)
        ) as stream:
            stream.write(data)
    except OSError:
        typer.echo(
            "Cannot write report. Choose a new file in a writable private directory.",
            err=True,
        )
        raise typer.Exit(5) from None
    typer.echo(f"Saved {format.value.upper()} ({len(data)} bytes).")
