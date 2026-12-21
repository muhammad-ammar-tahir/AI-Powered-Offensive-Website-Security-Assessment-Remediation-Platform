"""Preflight checks. These must work with no database or broker running."""

import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from pydantic import ValidationError

from tests.config_guard import generate_test_config, read_test_config


def test_existing_file_is_preserved(tmp_path: Path) -> None:
    existing = tmp_path / ".env.test"
    existing.write_text("preserve")
    with pytest.raises(FileExistsError):
        generate_test_config(existing)
    assert existing.read_text() == "preserve"


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="Missing .env.test"):
        read_test_config(tmp_path / ".env.test")


@pytest.mark.parametrize(
    ("key", "old", "new", "reason"),
    [
        ("DATABASE_URL", "/aegis_test", "/development", "Unsafe test database"),
        ("DATABASE_URL", ":55432/", ":5432/", "Unsafe test database"),
        ("REDIS_URL", ":56379/", ":6379/", "Unsafe test Redis"),
        ("CELERY_BROKER_URL", "/1", "/0", "Unsafe test Redis"),
        ("CELERY_RESULT_BACKEND", "/2", "/1", "Unsafe test Redis"),
        ("APP_ENV", "test", "development", "APP_ENV must be test"),
    ],
)
def test_reject_destination(tmp_path: Path, key: str, old: str, new: str, reason: str) -> None:
    config = generated_config(tmp_path)
    config[key] = config[key].replace(old, new)
    with pytest.raises(RuntimeError, match=reason):
        read_test_config(write_config(tmp_path, config))


def generated_config(tmp_path: Path) -> dict[str, str]:
    path = tmp_path / "generated.env"
    generate_test_config(path)
    return read_test_config(path)


def write_config(tmp_path: Path, config: dict[str, str]) -> Path:
    path = tmp_path / ".env.test"
    path.write_text("".join(f"{key}={value}\n" for key, value in config.items()))
    return path


@pytest.mark.parametrize("token", ["a" * 63, "a" * 65, "A" * 64, "g" * 64])
def test_service_token(tmp_path: Path, token: str) -> None:
    from app.core.config import Settings

    config = generated_config(tmp_path)
    read_test_config(write_config(tmp_path, config))
    Settings(SERVICE_AUTH_SECRET=config["SERVICE_AUTH_SECRET"])
    config["SERVICE_AUTH_SECRET"] = token
    with pytest.raises(RuntimeError, match="Unsafe test service"):
        read_test_config(write_config(tmp_path, config))
    with pytest.raises(ValidationError):
        Settings(SERVICE_AUTH_SECRET=token)


def test_effective_redis_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings
    from app.workers.celery_app import celery_app

    settings = get_settings()
    broker = os.environ["CELERY_BROKER_URL"]
    backend = os.environ["CELERY_RESULT_BACKEND"]

    def check_selection() -> None:
        matches = (
            os.environ["REDIS_URL"] == settings.REDIS_URL
            and celery_app.conf.broker_url == broker
            and celery_app.conf.broker_read_url == broker
            and celery_app.conf.broker_write_url == broker
            and celery_app.conf.result_backend == backend
        )
        assert matches, "Unexpected application, broker or result destination"
        assert [urlsplit(url).path for url in (settings.REDIS_URL, broker, backend)] == [
            "/0", "/1", "/2"
        ]

    check_selection()
    # Celery reads these variables independently. Also verify constructor wiring.
    monkeypatch.delenv("CELERY_BROKER_URL")
    monkeypatch.delenv("CELERY_RESULT_BACKEND")
    check_selection()


def test_reserved_redis_password_and_defaults(tmp_path: Path) -> None:
    from urllib.parse import quote, unquote

    from app.core.config import Settings

    path = tmp_path / "generated.env"
    raw = generate_test_config(path, reserved=True)["REDIS_PASSWORD"]
    config = read_test_config(path)
    settings = Settings(
        REDIS_URL=config["REDIS_URL"], CELERY_BROKER_URL=None, CELERY_RESULT_BACKEND=None,
    )
    for db, value in enumerate(
        (settings.REDIS_URL, settings.CELERY_BROKER_URL, settings.CELERY_RESULT_BACKEND)
    ):
        assert value
        url = urlsplit(value)
        assert (url.hostname, url.port, url.path) == ("127.0.0.1", 56379, f"/{db}")
        encoded = url.password or ""
        matches = encoded == quote(raw, safe="") and unquote(encoded) == raw
        assert matches, "Redis credentials must be encoded once"
