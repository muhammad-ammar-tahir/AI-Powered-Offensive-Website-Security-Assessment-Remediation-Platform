import os
import secrets
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.config_guard import read_test_config

# Load and validate test settings before importing application modules.
if any(name == "app" or name.startswith("app.") for name in sys.modules):
    raise RuntimeError("Application imported before test configuration")

default_path = Path(__file__).resolve().parent.parent / ".env.test"
env_test_path = Path(os.environ.get("AEGIS_TEST_ENV_FILE", str(default_path)))
os.environ.update(read_test_config(env_test_path))
os.environ.setdefault("APP_SECRET_KEY", secrets.token_hex(32))


@pytest.fixture(scope="session")
def test_database_url() -> str:
    return os.environ["DATABASE_URL"]


@pytest.fixture
def client() -> Generator[TestClient]:
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
