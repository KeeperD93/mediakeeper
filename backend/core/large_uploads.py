"""More than a little is only received from somebody signed in, and the largest files from an administrator.

A route is handed what it is sent once it has all arrived, hence before it checks who sends it. What
is read here only says that the cookie is one of ours, of that side: the route still decides, as for
any other.
"""
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from constants.auth import (
    ADMIN_SCOPE,
    COOKIE_NAME,
    NOT_AUTHENTICATED,
    PORTAL_COOKIE_NAME,
    PORTAL_SCOPE,
)
from constants.uploads import LARGE_UPLOAD_PATHS, OPEN_PATHS, OPEN_ROUTE_BODY_BYTES
from core.csrf_middleware import SAFE_METHODS
from core.security import decode_access_token

_ADMINISTRATOR = {COOKIE_NAME: ADMIN_SCOPE}
_ANYBODY_SIGNED_IN = _ADMINISTRATOR | {PORTAL_COOKIE_NAME: PORTAL_SCOPE}


def _may_be_large(scope: Scope) -> bool:
    """Past what a route open to all takes, or without a word on its size."""
    headers = Headers(scope=scope)
    size = headers.get("content-length", "0")
    return "transfer-encoding" in headers or not size.isdecimal() or int(size) > OPEN_ROUTE_BODY_BYTES


def _senders(scope: Scope) -> dict[str, str] | None:
    """The cookies one of which is asked for, each with its side. None: anybody may send this."""
    path = scope["path"].rstrip("/")
    if path in LARGE_UPLOAD_PATHS:
        return _ADMINISTRATOR
    # A page is asked for without a body, whatever a proxy says of it.
    if scope["method"] in SAFE_METHODS or path in OPEN_PATHS or not _may_be_large(scope):
        return None
    return _ANYBODY_SIGNED_IN


def _is_one_of(senders: dict[str, str], scope: Scope) -> bool:
    cookies = Request(scope).cookies
    claims = ((decode_access_token(cookies.get(name, "")), side) for name, side in senders.items())
    return any(read is not None and read["scope"] == side for read, side in claims)


class LargeUploadMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        app = self._app
        if scope["type"] == "http" and (senders := _senders(scope)) and not _is_one_of(senders, scope):
            app = JSONResponse({"detail": NOT_AUTHENTICATED}, status_code=401)
        await app(scope, receive, send)
