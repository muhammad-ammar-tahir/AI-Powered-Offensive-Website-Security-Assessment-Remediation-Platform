import os
import re
import sys
from collections.abc import Generator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

# Load and validate test settings before importing application modules.
if any(name == "app" or name.startswith("app.") for name in sys.modules):
    raise RuntimeError("Application imported before test configuration")

env_test_path = Path(__file__).resolve().parent.parent / ".env.test"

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

for key in required_keys:
    os.environ[key] = test_env[key]


@pytest.fixture(scope="session")
def test_database_url() -> str:
    return os.environ["DATABASE_URL"]


@pytest.fixture
def client() -> Generator[TestClient]:
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
