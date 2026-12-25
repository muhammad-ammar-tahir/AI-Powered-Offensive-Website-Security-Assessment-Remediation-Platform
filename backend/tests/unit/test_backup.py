import secrets
import shutil
from types import SimpleNamespace

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.services.backup import MAGIC, TABLES, Rows, encode, manifest, seal, unpack
from scripts import recovery


@pytest.mark.parametrize("fault", ["version", "revision", "count", "sha256", "path", "extra"])
def test_incompatible_authenticated_manifest(fault: str) -> None:
    key, nonce = secrets.token_bytes(32), secrets.token_bytes(12)
    rows: Rows = {t.name: [] for t in TABLES}
    metadata = manifest(rows)
    if fault == "path":
        rows["../../escape"] = []
    elif fault in {"count", "sha256"}:
        metadata["tables"]["projects"][fault] = 7
    else:
        metadata[fault] = "future"
    packet = encode({"manifest": metadata, "rows": rows})
    payload = MAGIC + nonce + AESGCM(key).encrypt(nonce, packet, MAGIC)
    with pytest.raises(ValueError):
        unpack(payload, key)


def test_corruption_and_key() -> None:
    key = secrets.token_bytes(32)
    blob = seal({t.name: [] for t in TABLES}, key)
    for damaged in [blob[:-1], blob[:-1] + bytes([blob[-1] ^ 1])]:
        with pytest.raises(InvalidTag):
            unpack(damaged, key)
    with pytest.raises(InvalidTag):
        unpack(blob, secrets.token_bytes(32))
    with pytest.raises(ValueError):
        unpack(b"other", key)


def test_dry_run_and_pressure(monkeypatch: pytest.MonkeyPatch) -> None:
    key = secrets.token_bytes(32)
    blob = seal({t.name: [] for t in TABLES}, key)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: SimpleNamespace(free=1))
    monkeypatch.setattr(recovery, "mkdtemp", lambda **kw: pytest.fail("unexpected destination"))
    assert recovery.recover(blob, key, "dry-run")["mode"] == "dry-run"
    with pytest.raises(ValueError):
        recovery.recover(blob, key, "drill")
