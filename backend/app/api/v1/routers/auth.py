from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_session_and_user, get_current_user
from app.core.config import get_settings
from app.core.rate_limit import check_login_rate_limit, get_client_ip, record_login_failure
from app.core.security import (
    generate_csrf_token,
    generate_session_token,
    hash_session_token,
    password_verify,
)
from app.db.session import get_db
from app.models import User, UserSession
from app.models.enums import AuditResult
from app.schemas.auth import LoginRequest, UserResponse
from app.services.audit import AuditService

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_auth_cookies(
    response: Response,
    raw_session: str,
    raw_csrf: str,
    remember: bool,
) -> None:
    settings = get_settings()
    is_prod = settings.APP_ENV.lower() == "production"
    max_age = settings.SESSION_MAX_AGE_SECONDS if remember else None

    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=raw_session,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=settings.CSRF_COOKIE_NAME,
        value=raw_csrf,
        httponly=False,
        samesite="lax",
        secure=is_prod,
        max_age=max_age,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(key=settings.SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(key=settings.CSRF_COOKIE_NAME, path="/")


@router.post("/login", response_model=UserResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    """Authenticate user by email/password and issue session + CSRF cookies."""
    normalized_email = payload.email.strip().lower()
    check_login_rate_limit(request, normalized_email)

    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent", "")

    user = (
        await db.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()

    if (
        user is None
        or not user.is_active
        or not password_verify(payload.password, user.password_hash)
    ):
        record_login_failure(request, normalized_email)
        await AuditService.record(
            db,
            actor_id=user.id if user is not None else None,
            actor_email=normalized_email,
            action="auth.login",
            target=normalized_email,
            ip=client_ip,
            result=AuditResult.FAILURE,
            details={"user_agent": user_agent},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    settings = get_settings()
    ttl_seconds = (
        settings.SESSION_MAX_AGE_SECONDS
        if payload.rememberDevice
        else min(settings.SESSION_MAX_AGE_SECONDS, 28800)
    )
    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=ttl_seconds)

    raw_session = generate_session_token()
    raw_csrf = generate_csrf_token()

    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_session_token(raw_session),
            expires_at=expires_at,
            remember=payload.rememberDevice,
        )
    )
    await AuditService.record(
        db,
        actor_id=user.id,
        actor_email=user.email,
        action="auth.login",
        target=user.email,
        ip=client_ip,
        result=AuditResult.SUCCESS,
        details={"user_agent": user_agent, "remember": payload.rememberDevice},
    )
    await db.commit()

    _set_auth_cookies(response, raw_session, raw_csrf, payload.rememberDevice)
    return UserResponse.model_validate(user)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    """Revoke active session if present, clear cookies, and record audit log."""
    settings = get_settings()
    raw_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent", "")

    if raw_token:
        token_hash = hash_session_token(raw_token)
        row = (
            await db.execute(
                select(UserSession, User)
                .join(User, User.id == UserSession.user_id)
                .where(
                    UserSession.token_hash == token_hash,
                    UserSession.revoked_at.is_(None),
                )
            )
        ).first()
        if row is not None:
            user_session, user = row
            user_session.revoked_at = datetime.now(UTC)
            await AuditService.record(
                db,
                actor_id=user.id,
                actor_email=user.email,
                action="auth.logout",
                target=user.email,
                ip=client_ip,
                result=AuditResult.SUCCESS,
                details={"user_agent": user_agent},
            )
            await db.commit()

    _clear_auth_cookies(response)
    return {"detail": "Logged out"}


@router.get("/me", response_model=UserResponse)
async def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    """Return the currently authenticated user."""
    return UserResponse.model_validate(current_user)


@router.post("/refresh", response_model=UserResponse)
async def refresh_session(
    response: Response,
    session_and_user: Annotated[tuple[UserSession, User], Depends(get_current_session_and_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserResponse:
    """Rotate session and CSRF tokens for an authenticated session."""
    old_session, user = session_and_user
    now = datetime.now(UTC)
    old_session.revoked_at = now

    settings = get_settings()
    ttl_seconds = (
        settings.SESSION_MAX_AGE_SECONDS
        if old_session.remember
        else min(settings.SESSION_MAX_AGE_SECONDS, 28800)
    )
    raw_session = generate_session_token()
    raw_csrf = generate_csrf_token()

    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_session_token(raw_session),
            expires_at=now + timedelta(seconds=ttl_seconds),
            remember=old_session.remember,
        )
    )
    await db.commit()

    _set_auth_cookies(response, raw_session, raw_csrf, old_session.remember)
    return UserResponse.model_validate(user)
