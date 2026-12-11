from fastapi import HTTPException, Request, status
from limits import RateLimitItemPerMinute
from slowapi import Limiter
from slowapi.util import get_remote_address

LOGIN_FAILURE_LIMIT = RateLimitItemPerMinute(5, 15)

limiter = Limiter(key_func=get_remote_address)


def get_client_ip(request: Request) -> str:
    """Extract client IP address from X-Forwarded-For or socket peer."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _login_failure_key(request: Request, email: str) -> str:
    return f"login_fail:{get_client_ip(request)}:{email.strip().lower()}"


def check_login_rate_limit(request: Request, email: str) -> None:
    """Raise 429 if IP+email has exceeded 5 failed login attempts in 15 minutes."""
    key = _login_failure_key(request, email)
    if not limiter._limiter.test(LOGIN_FAILURE_LIMIT, key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
        )


def record_login_failure(request: Request, email: str) -> None:
    """Increment the failed login counter for IP+email."""
    key = _login_failure_key(request, email)
    limiter._limiter.hit(LOGIN_FAILURE_LIMIT, key)

