"""Read synthetic findings using an existing local API session."""

import getpass
import json
import re
import sys
from typing import Annotated
from uuid import UUID

import httpx
import typer

app = typer.Typer(
    help="Read synthetic imports. Supply the current session via stdin or hidden prompt."
)


def session_token() -> str:
    token = (
        getpass.getpass("Session: ")
        if sys.stdin.isatty()
        else sys.stdin.readline(128).strip()
    )
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        typer.echo("Valid session required.", err=True)
        raise typer.Exit(3)
    return token


def read(ctx: typer.Context, project: UUID, finding: UUID | None, offset=0, limit=50):
    token = session_token()
    url = f"http://127.0.0.1:{ctx.obj or 8000}/api/v1/projects/{project}/findings"
    try:
        response = httpx.get(
            url + (f"/{finding}" if finding else ""),
            params=None if finding else {"offset": offset, "limit": limit},
            cookies={"session": token},
            timeout=5,
            trust_env=False,
            follow_redirects=False,
        )
        if response.status_code in (401, 403, 404):
            typer.echo(
                f"Access unavailable (HTTP {response.status_code}). Check session and project.",
                err=True,
            )
            raise typer.Exit(3)
        response.raise_for_status()
        data = response.json()
        rows = [data] if finding else data
        if not isinstance(rows, list):
            raise TypeError
        for row in rows:
            if row["project_id"] != str(project) or row["synthetic"] is not True:
                raise ValueError
            if finding and (
                row["id"] != str(finding)
                or row["batch"]["project_id"] != str(project)
                or row["observation"]["finding_id"] != str(finding)
            ):
                raise ValueError
    except httpx.HTTPError, ValueError, KeyError, TypeError:
        typer.echo("Invalid or unavailable local findings response.", err=True)
        raise typer.Exit(4) from None
    typer.echo(json.dumps(data, ensure_ascii=True))


@app.command("list")
def list_findings(
    ctx: typer.Context,
    project: UUID,
    offset: Annotated[int, typer.Option(min=0)] = 0,
    limit: Annotated[int, typer.Option(min=1, max=100)] = 50,
):
    """List one project page, newest first."""
    read(ctx, project, None, offset, limit)


@app.command()
def show(ctx: typer.Context, project: UUID, finding: UUID):
    """Show a single redacted finding with source metadata."""
    read(ctx, project, finding)
