"""Shared I/O guard for synthetic in-memory parser fixtures."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from uuid import UUID

import pytest

from app.services.report_import import ImportPreview, parse_fixture

PROJECT, ACTOR = UUID(int=101), UUID(int=102)


@contextmanager
def offline(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[bytes], ImportPreview]]:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("External I/O attempted during fixture parsing")

    def parse(document: bytes) -> ImportPreview:
        return parse_fixture(document, project_id=PROJECT, actor_id=ACTOR)

    with monkeypatch.context() as guard:
        for target in (
            "builtins.open",
            "io.open",
            "os.open",
            "os.listdir",
            "os.scandir",
            "os.readlink",
            "socket.gethostbyaddr",
            "socket.gethostbyname_ex",
            "os.system",
            "os.popen",
            "subprocess.Popen",
            "socket.getaddrinfo",
            "socket.gethostbyname",
            "socket.socket",
            "socket.create_connection",
            "os.posix_spawn",
            "os.execve",
            "os.fork",
            "sqlalchemy.orm.Session.add",
            "sqlalchemy.orm.Session.execute",
            "sqlalchemy.orm.Session.commit",
        ):
            guard.setattr(target, forbidden)
        yield parse
