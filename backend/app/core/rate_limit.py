import asyncio
import hashlib
import ipaddress
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, status
from limits import RateLimitItemPerMinute
from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings

LOGIN_FAILURE_LIMIT = RateLimitItemPerMinute(5, 15)
LOGIN_BYTES = 8192


class LoginBodyLimit:
    """Bound buffered login JSON even for chunked bodies without Content-Length."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].rstrip("/") != "/api/v1/auth/login":
            await self.app(scope, receive, send)
            return
        remaining = LOGIN_BYTES

        async def limited() -> Message:
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                raise HTTPException(413, "Sign-in request too large")
            return message

        await self.app(scope, limited, send)


def _storage_uri() -> str:
    url = urlsplit(get_settings().REDIS_URL)
    options = "socket_connect_timeout=1&socket_timeout=1"
    return url._replace(query="&".join(filter(None, (url.query, options)))).geturl()


limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=_storage_uri(),
)


def _is_trusted_proxy(peer_ip: str, trusted_proxies_csv: str) -> bool:
    if not trusted_proxies_csv.strip():
        return False
    try:
        peer = ipaddress.ip_address(peer_ip)
    except ValueError:
        return False
    for raw_cidr in trusted_proxies_csv.split(","):
        cleaned = raw_cidr.strip()
        if not cleaned:
            continue
        try:
            if peer in ipaddress.ip_network(cleaned, strict=False):
                return True
        except ValueError:
            continue
    return False


def get_client_ip(request: Request) -> str:
    """Extract client IP, trusting X-Forwarded-For only from configured TRUSTED_PROXIES."""
    peer_ip = request.client.host if request.client and request.client.host else "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded or len(forwarded) > 1024:
        return peer_ip
    # Walk toward the client only while each immediate sender is trusted.
    trusted = get_settings().TRUSTED_PROXIES
    current = peer_ip
    for hop in reversed(forwarded.split(",")):
        if not _is_trusted_proxy(current, trusted):
            break
        try:
            if "%" in hop:
                return peer_ip
            current = str(ipaddress.ip_address(hop.strip()))
        except ValueError:
            return peer_ip
    return current


async def _login_limit(request: Request, email: str, *, failure: bool) -> None:
    identity = f"{get_client_ip(request)}:{email.strip().lower()}"
    key = "login_fail:" + hashlib.sha256(identity.encode()).hexdigest()
    strategy = limiter._limiter
    operation = strategy.hit if failure else strategy.test
    try:
        async with asyncio.timeout(2):
            allowed = await asyncio.to_thread(operation, LOGIN_FAILURE_LIMIT, key)
    except Exception:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Sign-in temporarily unavailable"
        ) from None
    if not allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many failed login attempts. Please try again later.",
        )


async def check_login_rate_limit(request: Request, email: str) -> None:
    await _login_limit(request, email, failure=False)


async def record_login_failure(request: Request, email: str) -> None:
    await _login_limit(request, email, failure=True)


def reset_rate_limiter() -> None:
    """Only the guarded, isolated tests reset counters."""
    if get_settings().APP_ENV != "test":
        raise RuntimeError("Rate limit reset requires test configuration")
    limiter.reset()
