"""The session cookies of the backoffice and of the portal."""
import time

from fastapi import Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from constants.auth import ADMIN_SCOPE, COOKIE_NAME, PORTAL_COOKIE_NAME, PORTAL_SCOPE
from core.security import (
    decode_access_token,
    get_cookie_samesite,
    should_use_secure_cookies,
    sign_token,
)
from services.auth_sessions import close_sessions, is_due_for_renewal, renewed

from ._csrf import ensure_csrf_cookie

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
    # No cache on the way may keep an answer that carries a session.
    response.headers["Cache-Control"] = "no-store"


def renew_session_cookies(request: Request, response: Response, session: dict) -> None:
    """Move the end of the session this visit goes by, when it is time to, on both sides when
    the browser holds both: one of them alone may be in use for months. The cookies go out
    with an answer in JSON, which every open page asks for within seconds."""
    if not is_due_for_renewal(session):
        return
    for scope, name in _COOKIE_OF.items():
        held = decode_access_token(request.cookies.get(name, ""))
        if held and held["sid"] == session["sid"]:
            set_session_cookie(request, response, renewed(held), scope)
    ensure_csrf_cookie(response, request)


def clear_session_cookie(response: Response, scope: str) -> None:
    response.delete_cookie(key=_COOKIE_OF[scope], path="/")


async def close_sessions_of_browser(request: Request, db: AsyncSession) -> None:
    """Close for good what this browser was signed in to, on both sides, and commit."""
    await close_sessions(db, *(request.cookies.get(name) for name in _COOKIE_OF.values()))
    await db.commit()
