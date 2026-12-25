import logging
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_session_token
from app.db.session import get_db
from app.models import User, UserSession
from app.models.enums import UserRole


def require_job_runtime() -> None:
    if get_settings().local_only:
        raise HTTPException(403, "Network testing and scan jobs are disabled")


def require_provider_runtime() -> None:
    settings = get_settings()
    if settings.local_only and not settings.LOCAL_AI_FIXTURE:
        raise HTTPException(403, "AI providers are disabled")


async def active_session(
    db: AsyncSession, raw_token: str,
) -> tuple[UserSession, User] | None:
    """Resolve the current session and role on every HTTP or socket decision."""
    token_hash = hash_session_token(raw_token)
    now = datetime.now(UTC)
    stmt = (
        select(UserSession, User).execution_options(populate_existing=True)
        .join(User, User.id == UserSession.user_id)
        .where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            User.is_active.is_(True),
        )
    )
    row = (await db.execute(stmt)).first()
    return (row[0], row[1]) if row else None


async def get_current_session_and_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> tuple[UserSession, User]:
    """Validate session cookie against Postgres sessions table and return (session, user)."""
    settings = get_settings()
    raw_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    row = await active_session(db, raw_token)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        )

    user_session, user = row
    return user_session, user


async def get_current_user(
    session_and_user: Annotated[tuple[UserSession, User], Depends(get_current_session_and_user)],
) -> User:
    """Return the currently authenticated user."""
    _, user = session_and_user
    return user


def require_role(
    *allowed_roles: UserRole | str,
) -> Callable[..., Coroutine[Any, Any, User]]:
    """Dependency factory enforcing that the authenticated user has one of the allowed roles."""
    normalized = {UserRole(r) for r in allowed_roles}

    async def _role_guard(
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        if current_user.role not in normalized:
            logging.getLogger(__name__).warning(
                "Access denied reason=role actor=%s", current_user.id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions",
            )
        return current_user

    return _role_guard

