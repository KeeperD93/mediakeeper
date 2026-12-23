"""The session cookies of the backoffice and of the portal."""
import time

from fastapi import Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from constants.auth import ADMIN_SCOPE, COOKIE_NAME, PORTAL_COOKIE_NAME, PORTAL_SCOPE
from core.security import (
    get_cookie_samesite,
    should_use_secure_cookies,
    sign_token,
)
from services.auth_sessions import close_sessions

_COOKIE_OF = {ADMIN_SCOPE: COOKIE_NAME, PORTAL_SCOPE: PORTAL_COOKIE_NAME}


def set_session_cookie(request: Request, response: Response, session: dict, scope: str) -> None:
    """Give the browser this session on one side. The cookie ends with its token."""
    response.set_cookie(
        key=_COOKIE_OF[scope],
        value=sign_token({**session, "scope": scope}),
        httponly=True,
        secure=should_use_secure_cookies(request),
        samesite=get_cookie_samesite(request),
        path="/",
        max_age=max(0, session["exp"] - int(time.time())),
    )


def clear_session_cookie(response: Response, scope: str) -> None:
    response.delete_cookie(key=_COOKIE_OF[scope], path="/")


async def close_sessions_of_browser(request: Request, db: AsyncSession) -> None:
    """Close for good what this browser was signed in to, on both sides, and commit."""
    await close_sessions(db, *(request.cookies.get(name) for name in _COOKIE_OF.values()))
    await db.commit()
