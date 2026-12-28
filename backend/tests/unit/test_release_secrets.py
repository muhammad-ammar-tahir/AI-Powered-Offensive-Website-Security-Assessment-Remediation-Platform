import logging
import secrets
from pathlib import Path

import pytest
from fastapi import Request
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.logging import EvidenceAccessFilter
from app.core.rate_limit import get_client_ip


@pytest.mark.parametrize(
    "field",
    [
        "APP_SECRET_KEY",
        "SERVICE_AUTH_SECRET",
        "DATABASE_URL",
        "REDIS_URL",
    ],
)
@pytest.mark.parametrize("missing", [True, False])
def test_invalid_production_settings(
    monkeypatch: pytest.MonkeyPatch, field: str, missing: bool
) -> None:
    marker = secrets.token_hex(30)
    monkeypatch.setenv("APP_ENV", "production")
    if missing:
        monkeypatch.delenv(field, raising=False)
    else:
        monkeypatch.setenv(field, marker)
    with pytest.raises(ValidationError) as error:
        Settings()
    assert marker not in str(error.value)


def test_independent_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_SECRET_KEY", get_settings().SERVICE_AUTH_SECRET)
    with pytest.raises(ValidationError):
        Settings()


def test_proxy_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "TRUSTED_PROXIES", "10.0.0.0/8")

    def address(value: bytes) -> str:
        req = Request(
            {"type": "http", "client": ("10.1.1.1", 80), "headers": [(b"x-forwarded-for", value)]}
        )
        return get_client_ip(req)

    assert address(b"192.0.2.1, 203.0.113.2, 10.1.1.2") == "203.0.113.2"
    assert address(b"invalid") == "10.1.1.1"


def test_auth_log_target_redacted() -> None:
    marker = secrets.token_hex(24)
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        1,
        "%s %s %s %s %s",
        ("peer", "POST", "/api/v1/auth/login?value=" + marker, "1.1", 401),
        None,
    )
    EvidenceAccessFilter().filter(record)
    assert marker not in record.getMessage()


def test_package_risk_gate(tmp_path: Path) -> None:
    from scripts.verify_packages import ROOT, check_risks

    source = ROOT / "docs/P6_RISKS.csv"
    check_risks(source)
    copy = tmp_path / "risks.csv"
    register = source.read_text()
    for severity in ("high", "critical"):
        copy.write_text(register + f"P6-900,{severity},open,module,impact,fix,test,reviewer\n")
        with pytest.raises(ValueError, match="Release blocked by P6-900"):
            check_risks(copy)
    copy.write_text(register.splitlines()[0] + "\n")
    with pytest.raises(ValueError, match="Required review entries missing"):
        check_risks(copy)
    for key in ("P6-13", "P6-14", "P6-15"):
        copy.write_text("".join(r for r in register.splitlines(True) if not r.startswith(key)))
        with pytest.raises(ValueError, match="Required review entries missing"):
            check_risks(copy)


def test_retired_auth_dependencies() -> None:
    import tomllib

    from scripts.verify_packages import ROOT

    lock = tomllib.loads((ROOT / "backend/uv.lock").read_text())
    names = {package["name"] for package in lock["package"]}
    assert names.isdisjoint({"python-jose", "ecdsa", "rsa", "pyasn1"})
    assert {"bcrypt", "cryptography"} <= names
