"""FastAPI dependency: resolve the current user via a JWT cookie/header."""
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from constants.auth import ADMIN_SCOPE, COOKIE_NAME, MUST_CHANGE_PASSWORD
from core.database import get_db, release_connection
from core.proxy import get_client_ip
from models.user import User
from services.auth_sessions import load_admin_session, read_session

from ._cookies import renew_session_cookies


async def _admin_of(request: Request, db: AsyncSession) -> tuple[User, dict]:
    session = read_session(request.cookies.get(COOKIE_NAME), ADMIN_SCOPE)
    return await load_admin_session(db, session, get_client_ip(request)), session


async def get_current_user(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> User:
    """Verify the JWT cookie and return the current admin user. Some calls renew
    their session (``RENEWED_BY``).

    Cookies-only on purpose: the legacy ``Authorization: Bearer`` fallback
    was removed so a stolen JWT can no longer be replayed via header.
    """
    user, session = await _admin_of(request, db)
    request.state.signed_in_as = user.username  # Read by the rate limit.
    renew_session_cookies(request, response, session)

    ALLOWED_PATHS = {"/api/auth/change-password", "/api/auth/me", "/api/auth/preferences", "/api/auth/logout"}
    if user.must_change_password and request.url.path not in ALLOWED_PATHS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=MUST_CHANGE_PASSWORD,
        )

    return user


async def admin_at_the_files(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> User:
    """The same, for a route that works on files: a disk may be long to answer, and a copy lasts for minutes.
    The connection that served to check the session goes back first, or a few of them would leave every page without one."""
    await release_connection(db)
    return user


async def resolve_valid_admin_session(
    request: Request,
    db: AsyncSession,
) -> User | None:
    """Resolve the admin user behind a light-auth request, or ``None``.

    Shared by the soft boundaries (onboarding status, full-health gate) that
    accept a plain valid admin JWT without the strict dependency's UX gate. It
    runs get_current_user's live checks MINUS the must-change-password gate (the
    bootstrap admin must reach the wizard with the seed password pending) and
    MINUS the typed 401/403 errors (any failure returns ``None``; callers pick the
    soft fallback). For the strict raising dependency, use :func:`get_current_user`.
    """
    try:
        user, _ = await _admin_of(request, db)
        return user
    except HTTPException:
        return None
