import ipaddress

from fastapi import HTTPException, Request, status
from limits import RateLimitItemPerMinute
from limits.strategies import RateLimiter
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import get_settings

LOGIN_FAILURE_LIMIT = RateLimitItemPerMinute(5, 15)

limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=get_settings().REDIS_URL,
    in_memory_fallback_enabled=True,
)


def _active_rate_limiter() -> RateLimiter:
    fallback = getattr(limiter, "_fallback_limiter", None)
    if isinstance(fallback, RateLimiter):
        try:
            storage = limiter._storage
            if storage is not None and not storage.check():
                return fallback
        except Exception:
            return fallback
    return limiter._limiter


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
    if forwarded and _is_trusted_proxy(peer_ip, get_settings().TRUSTED_PROXIES):
        first_hop = forwarded.split(",")[0].strip()
        if first_hop:
            return first_hop
    return peer_ip


def _login_failure_key(request: Request, email: str) -> str:
    return f"login_fail:{get_client_ip(request)}:{email.strip().lower()}"


def check_login_rate_limit(request: Request, email: str) -> None:
    """Raise 429 if IP+email has exceeded 5 failed login attempts in 15 minutes."""
    key = _login_failure_key(request, email)
    rl = _active_rate_limiter()
    if not rl.test(LOGIN_FAILURE_LIMIT, key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
        )


def record_login_failure(request: Request, email: str) -> None:
    """Increment the failed login counter for IP+email."""
    key = _login_failure_key(request, email)
    rl = _active_rate_limiter()
    rl.hit(LOGIN_FAILURE_LIMIT, key)


def reset_rate_limiter() -> None:
    """Reset rate-limit storage (falls back to in-memory storage if Redis is unreachable)."""
    try:
        limiter.reset()
    except Exception:
        fallback = getattr(limiter, "_fallback_limiter", None)
        if isinstance(fallback, RateLimiter):
            fallback.storage.reset()
