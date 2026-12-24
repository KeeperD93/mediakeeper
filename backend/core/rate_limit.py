"""Shared slowapi limiter and key helpers.

Lives outside ``main.py`` so route modules can decorate handlers with
``@limiter.limit(...)`` without an import cycle. ``main`` re-exports the
same instance to bind the middleware and exception handler.

storage=in-memory: acceptable for single-instance deployments (NAS).
Switch ``storage_uri`` to redis://... if MediaKeeper ever runs as
multi-replica; the per-IP buckets currently live in the worker
process only.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from math import ceil

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from fastapi.routing import iter_route_contexts
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import _get_route_name, sync_check_limits
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.routing import Match

from constants.auth import COOKIE_NAME, PORTAL_COOKIE_NAME
from constants.security import LOGIN_RATE_LIMITED, UNKNOWN_CLIENT_IP
from core.log_redaction import LogRedactor
from core.log_text import one_line
from core.proxy import get_client_ip
from core.security import decode_access_token

logger = logging.getLogger("mediakeeper.rate_limit")

# The longest real path holds a series name: a few hundred characters. A longer one
# only fills the memory, where each counted path stays for a minute, and the log.
_MAX_PATH_CHARS = 2000
_MAX_LOG_CHARS = 300


def ip_key(request: Request) -> str:
    """Slowapi default key — real client IP after proxy header rewrite, or one
    shared bucket when the request carries no usable IP."""
    return get_client_ip(request) or UNKNOWN_CLIENT_IP


def admin_user_or_ip_key(request: Request) -> str:
    """Key on the authenticated admin username when available, fall back
    to the client IP otherwise. Used by ``/api/auth/change-password`` so
    the quota tracks the account, not the network egress — a router NAT
    sharing one IP across the household must not throttle a legitimate
    user just because someone else hit ``/login`` recently.
    """
    token = request.cookies.get(COOKIE_NAME)
    if token:
        payload = decode_access_token(token)
        username = (payload or {}).get("sub")
        if username:
            return f"user:{username}"
    return f"ip:{ip_key(request)}"


def portal_user_or_ip_key(request: Request) -> str:
    """Same idea as ``admin_user_or_ip_key`` but on the Portal cookie.
    Used by hot endpoints (availability lookup, chat send) where a
    legitimate user must keep their own per-account budget intact even
    when sharing an IP with the rest of the household."""
    token = request.cookies.get(PORTAL_COOKIE_NAME)
    if token:
        payload = decode_access_token(token)
        username = (payload or {}).get("sub")
        if username:
            return f"user:{username}"
    return f"ip:{ip_key(request)}"


limiter = Limiter(key_func=ip_key, default_limits=["120/minute"])
_GENERAL_LIMIT = next(iter(limiter._default_limits[0]))

# slowapi counts by path, where ``/rooms/1``, ``/rooms/01`` and ``/rooms/+1`` differ: a
# route with a number in its path takes ``shared_limit`` and a fixed scope instead.

# For the admin routes a screen calls back to back, for each selected item or few of
# them: a season to rename, or thousands of duplicates sent by twenties, passes the default.
PER_ITEM_LIMIT = "3600/minute"


class _RefusalLogFilter(logging.Filter):
    """slowapi logs the path of a refused call as the visitor wrote it. Masked before
    it is cut: half a token would no longer look like one."""

    def filter(self, record: logging.LogRecord) -> bool:
        LogRedactor().filter(record)
        record.msg, record.args = one_line(record.getMessage(), _MAX_LOG_CHARS), None
        return True


logging.getLogger("slowapi").addFilter(_RefusalLogFilter())


def _find_endpoint(request: Request) -> Callable | None:
    """The handler the app is about to run, in routers included at any depth.

    slowapi's own lookup reads ``app.routes`` only, where FastAPI keeps an
    included router as a single entry without a handler."""
    for route in iter_route_contexts(request.app.routes):
        match, _ = route.matches(request.scope)
        if match == Match.FULL:
            return route.endpoint
    return None


class GeneralRateLimitMiddleware(BaseHTTPMiddleware):
    """Count every API call: against the route's own limit, or the general one.

    An ``/api/`` call whose handler is not found is counted too: a lookup that an
    upgrade breaks must not lift the limit in silence."""

    async def dispatch(self, request: Request, call_next) -> Response:
        # A route also answers with a line feed after its path, and calls are counted
        # by path: left in place, it would double every limit, sign-in included.
        request.scope["path"] = path = request.scope["path"].rstrip("\n")
        if len(path) > _MAX_PATH_CHARS:
            return JSONResponse({"detail": "uri_too_long"}, status_code=414)
        endpoint = _find_endpoint(request)
        if endpoint is not None and limiter.enabled:
            name = _get_route_name(endpoint)
            if own_limits := limiter._route_limits.get(name):
                key = (own_limits[0].key_func(request), name)
                return await self._call_with_own_limit(request, call_next, key)
        if endpoint is not None or path.startswith("/api/"):
            refusal, _ = sync_check_limits(limiter, request, endpoint, request.app)
            if refusal is not None:
                return refusal
        return await call_next(request)

    async def _call_with_own_limit(self, request: Request, call_next, key: tuple[str, str]) -> Response:
        """A route's own limit only runs once the call is accepted. One refused before
        it (no session, a body that does not fit) counts against the general limit, for
        whoever the route counts: a stranger never uses up the calls of a member."""
        if not limiter.limiter.test(_GENERAL_LIMIT.limit, *key):
            return self._too_many(request, key)
        try:
            answer = await call_next(request)
        except Exception:
            limiter.limiter.hit(_GENERAL_LIMIT.limit, *self._who_called(request, key))
            raise
        # slowapi sets it as soon as it looks at a limit: the handler ran.
        if hasattr(request.state, "view_rate_limit"):
            return answer
        key = self._who_called(request, key)
        return answer if limiter.limiter.hit(_GENERAL_LIMIT.limit, *key) else self._too_many(request, key)

    @staticmethod
    def _who_called(request: Request, key: tuple[str, str]) -> tuple[str, str]:
        """A cookie names a member; only their session, found good, says it is them. A call
        refused before that counts for its address, without holding back who is signed in there."""
        counted, name = key
        if counted.startswith("user:") and counted != f"user:{getattr(request.state, 'signed_in_as', None)}":
            return f"ip:{ip_key(request)}", name
        return key

    @staticmethod
    def _too_many(request: Request, key: tuple[str, str]) -> Response:
        logger.warning("[RATE-LIMIT] %s: too many refused calls to %s", *key)
        request.state.view_rate_limit = (_GENERAL_LIMIT.limit, key)
        return rate_limit_exceeded_handler(request, RateLimitExceeded(_GENERAL_LIMIT))


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> Response:
    """The sign-in limit gives its code and its wait, for the sign-in page to show.
    Any other 429 keeps slowapi's body, which the shared toast speaks for."""
    if exc.detail != LOGIN_RATE_LIMITED:
        return _rate_limit_exceeded_handler(request, exc)
    item, keys = request.state.view_rate_limit
    reset_at = limiter.limiter.get_window_stats(item, *keys).reset_time
    return JSONResponse(
        {"detail": LOGIN_RATE_LIMITED},
        status_code=429,
        headers={"Retry-After": str(max(1, ceil(reset_at - time.time())))},
    )
