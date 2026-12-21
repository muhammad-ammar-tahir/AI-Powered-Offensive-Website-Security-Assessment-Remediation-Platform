"""Validate test destinations before importing any application module."""

import re
import secrets
from pathlib import Path
from urllib.parse import quote, urlsplit

from dotenv import dotenv_values
from sqlalchemy.engine import make_url


def read_test_config(env_test_path: Path) -> dict[str, str]:
    if not env_test_path.is_file():
        raise RuntimeError("Missing .env.test")

    test_env = {
        key: value
        for key, value in dotenv_values(env_test_path, interpolate=False).items()
        if value is not None
    }

    required_keys = (
        "APP_ENV",
        "DATABASE_URL",
        "REDIS_URL",
        "CELERY_BROKER_URL",
        "CELERY_RESULT_BACKEND",
        "SERVICE_AUTH_SECRET",
    )

    for key in required_keys:
        if not test_env.get(key):
            raise RuntimeError(f"Missing test configuration: {key}")

    test_service_secret = test_env.get("SERVICE_AUTH_SECRET") or ""

    if not re.fullmatch(r"[0-9a-f]{64}", test_service_secret):
        raise RuntimeError("Unsafe test service authentication secret")

    if test_env["APP_ENV"] != "test":
        raise RuntimeError("APP_ENV must be test")

    database = make_url(test_env["DATABASE_URL"])

    if (
        database.drivername != "postgresql+psycopg"
        or database.host != "127.0.0.1"
        or database.port != 55432
        or database.database != "aegis_test"
        or database.username != "security_test"
        or not database.password
        or database.query
    ):
        raise RuntimeError("Unsafe test database configuration")

    redis_databases = {
        "REDIS_URL": "/0",
        "CELERY_BROKER_URL": "/1",
        "CELERY_RESULT_BACKEND": "/2",
    }

    for key, expected_db in redis_databases.items():
        url = urlsplit(test_env[key])

        if (
            url.scheme != "redis"
            or url.hostname != "127.0.0.1"
            or url.port != 56379
            or url.path != expected_db
            or not url.password
            or url.query
            or url.fragment
        ):
            raise RuntimeError(f"Unsafe test Redis configuration: {key}")
    return {key: test_env[key] for key in required_keys}


def generate_test_config(path: Path, *, reserved: bool = False) -> dict[str, str]:
    """Render a fresh, private file. Never replace a pre-existing file."""
    credentials = {
        name: secrets.token_hex(32)
        for name in ("POSTGRES_PASSWORD", "REDIS_PASSWORD", "SERVICE_AUTH_SECRET")
    }
    if reserved:
        credentials["REDIS_PASSWORD"] += ":@/?#%2F+&="
    template = Path(__file__).with_name("test.env.example").read_text()
    for name, value in credentials.items():
        if name == "REDIS_PASSWORD":
            value = quote(value, safe="")
        template = template.replace(f"@{name}@", value)
    with path.open("x") as stream:
        path.chmod(0o600)
        stream.write(template)
    return credentials
