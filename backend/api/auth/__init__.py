"""
/api/auth router — package split into modules (<= 300 lines).

Re-exports kept for ``from api.auth import X`` import-path compatibility.
"""
from fastapi import APIRouter

from ._cookies import COOKIE_NAME, PORTAL_COOKIE_NAME, renew_session_cookies
from ._csrf import (
    CSRF_COOKIE_NAME,
    ensure_csrf_cookie,
    require_csrf,
    rotate_csrf_cookie,
)
from ._deps import (
    admin_at_the_files,
    get_current_user,
    resolve_valid_admin_session,
)
from ._portal import ensure_portal_admin_profile, grant_portal_admin_session
from .login import router as _login_router
from .profile import router as _profile_router

router = APIRouter(prefix="/api/auth", tags=["auth"])
router.include_router(_login_router)
router.include_router(_profile_router)

__all__ = [
    "COOKIE_NAME",
    "CSRF_COOKIE_NAME",
    "PORTAL_COOKIE_NAME",
    "admin_at_the_files",
    "ensure_portal_admin_profile",
    "ensure_csrf_cookie",
    "get_current_user",
    "grant_portal_admin_session",
    "renew_session_cookies",
    "resolve_valid_admin_session",
    "require_csrf",
    "rotate_csrf_cookie",
    "router",
]
