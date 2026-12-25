"""Local credential storage only. No provider client or network capability."""

import base64
import os
import stat
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


class KeyUnavailable(Exception):
    """Missing, unsafe or unauthentic installation material."""


def _cipher() -> AESGCM:
    path = get_settings().AI_INSTALLATION_KEY_FILE
    if not os.path.isabs(path):
        raise KeyUnavailable
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) not in (0o400, 0o600)
                or info.st_nlink != 1
            ):
                raise KeyUnavailable
            key = os.read(fd, 33)
        finally:
            os.close(fd)
    except (OSError, ValueError):
        raise KeyUnavailable from None
    if len(key) != 32:
        raise KeyUnavailable
    return AESGCM(key)


def _scope(owner: UUID, provider: str) -> bytes:
    return b"aegis:ai:v1:" + owner.bytes + provider.encode()


def seal(owner: UUID, provider: str, credential: bytes) -> str:
    nonce = os.urandom(12)
    data = _cipher().encrypt(nonce, credential, _scope(owner, provider))
    return "v1:" + base64.b64encode(nonce + data).decode("ascii")


def unseal(owner: UUID, provider: str, envelope: str) -> bytes:
    if not envelope.startswith("v1:"):
        raise KeyUnavailable
    try:
        data = base64.b64decode(envelope[3:], validate=True)
        return _cipher().decrypt(data[:12], data[12:], _scope(owner, provider))
    except (InvalidTag, ValueError):
        raise KeyUnavailable from None
