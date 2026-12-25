import secrets

from fastapi.responses import JSONResponse
from sqlalchemy import select
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import get_settings
from app.core.security import derive_session_csrf_token, hash_session_token
from app.db.session import AsyncSessionLocal, get_db
from app.models import UserSession

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CSRF_EXEMPT_PATHS = frozenset({"/api/v1/auth/login"})


async def _verify_session_csrf(
    request: Request,
    raw_session_token: str,
    presented_csrf: str,
    app_secret_key: str,
) -> bool:
    token_hash = hash_session_token(raw_session_token)
    override = request.app.dependency_overrides.get(get_db)

    if override is not None:
        agen = override()
        db = await anext(agen)
        try:
            row = (
                await db.execute(
                    select(UserSession.id, UserSession.csrf_secret).where(
                        UserSession.token_hash == token_hash,
                        UserSession.revoked_at.is_(None),
                    )
                )
            ).first()
        finally:
            await agen.aclose()
    else:
        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    select(UserSession.id, UserSession.csrf_secret).where(
                        UserSession.token_hash == token_hash,
                        UserSession.revoked_at.is_(None),
                    )
                )
            ).first()

    if row is None:
        return True  # Let auth dependency return 401 for unknown/revoked sessions
    session_id, csrf_secret = row
    if not csrf_secret:
        return False
    expected = derive_session_csrf_token(session_id, csrf_secret, app_secret_key)
    return secrets.compare_digest(presented_csrf, expected)


class CSRFMiddleware(BaseHTTPMiddleware):
    """Session-bound double-submit cookie CSRF protection for mutating /api/v1/* endpoints."""

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        path = request.url.path.rstrip("/") or "/"
        if (
            request.method.upper() in UNSAFE_METHODS
            and path.startswith("/api/v1")
            and path not in CSRF_EXEMPT_PATHS
        ):
            settings = get_settings()
            cookie_token = request.cookies.get(settings.CSRF_COOKIE_NAME)
            header_token = request.headers.get(settings.CSRF_HEADER_NAME)
            if (
                not cookie_token
                or not header_token
                or not cookie_token.isascii()
                or not header_token.isascii()
                or not secrets.compare_digest(cookie_token, header_token)
            ):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "CSRF token missing or invalid"},
                )

            raw_session = request.cookies.get(settings.SESSION_COOKIE_NAME)
            if raw_session:
                valid_binding = await _verify_session_csrf(
                    request, raw_session, cookie_token, settings.APP_SECRET_KEY
                )
                if not valid_binding:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "CSRF token does not match active session"},
                    )
        return await call_next(request)
