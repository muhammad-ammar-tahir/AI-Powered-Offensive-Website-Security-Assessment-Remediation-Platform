import asyncio
import hashlib
import hmac
import secrets
import uuid

import bcrypt
from fastapi import HTTPException, status

MIN_PASSWORD_BYTES = 8
MAX_PASSWORD_BYTES = 72


def validate_password_bytes(password: str) -> bytes:
    """Validate UTF-8 password byte length for bcrypt (8-72 bytes)."""
    raw = password.encode("utf-8")
    if len(raw) < MIN_PASSWORD_BYTES or len(raw) > MAX_PASSWORD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Password must be between {MIN_PASSWORD_BYTES} and {MAX_PASSWORD_BYTES} bytes",
        )
    return raw


def password_hash(password: str) -> str:
    """Hash a plaintext password using bcrypt with cost factor 12."""
    raw = validate_password_bytes(password)
    try:
        salt = bcrypt.gensalt(rounds=12)
        hashed = bcrypt.hashpw(raw, salt)
        return hashed.decode("utf-8")
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid password input for hashing",
        ) from exc


def password_verify(password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    raw = password.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(raw, hashed_password.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid password or hash format",
        ) from exc


async def password_hash_async(password: str) -> str:
    """Run bcrypt password_hash off the event loop."""
    return await asyncio.to_thread(password_hash, password)


async def password_verify_async(password: str, hashed_password: str) -> bool:
    """Run bcrypt password_verify off the event loop."""
    return await asyncio.to_thread(password_verify, password, hashed_password)


def generate_session_token() -> str:
    """Generate a cryptographically random opaque session token."""
    return secrets.token_urlsafe(32)


def generate_csrf_token() -> str:
    """Generate a cryptographically random CSRF secret."""
    return secrets.token_urlsafe(32)


def derive_session_csrf_token(
    session_id: uuid.UUID | str,
    csrf_secret: str,
    app_secret_key: str,
) -> str:
    """Derive a session-bound double-submit CSRF token via HMAC-SHA256."""
    msg = f"{session_id}:{csrf_secret}".encode()
    return hmac.new(app_secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def hash_session_token(raw_token: str) -> str:
    """Compute a SHA-256 hex digest for storing session tokens at rest."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
