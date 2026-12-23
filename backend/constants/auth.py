"""Session cookie names shared by the auth routes, the CSRF middleware and the
rate-limit keys, the two sides a session can open, and the session refusal codes
shared by whatever reads a cookie and the admin sign-in.

Kept out of ``api.auth`` so ``core`` modules can read them without importing
the auth routers, which import ``core`` back.
"""
from typing import Final

from core.instance_role import cookie_suffix

__all__ = [
    "COOKIE_NAME",
    "CSRF_COOKIE_NAME",
    "PORTAL_COOKIE_NAME",
    "ADMIN_SCOPE",
    "PORTAL_SCOPE",
    "NOT_AUTHENTICATED",
    "TOKEN_INVALID",
    "USER_NOT_FOUND",
    "SESSION_REVOKED",
    "PROFILE_MISSING",
    "BACKOFFICE_FORBIDDEN",
    "MUST_CHANGE_PASSWORD",
    "PORTAL_CLOSED",
]

#: Admin (backoffice) JWT cookie. A test instance adds its role to the name of its two
#: session cookies, settled as it starts.
COOKIE_NAME: Final[str] = "mk_token" + cookie_suffix()
#: The portal uses a distinct cookie so an Emby-authenticated user can never
#: reach the backoffice, even if rq_token leaks.
PORTAL_COOKIE_NAME: Final[str] = "rq_token" + cookie_suffix()
#: Double-submit CSRF token: readable by the SPA, which echoes it in X-CSRF-Token. Every
#: instance at an address shares it: only compared with itself, it opens nothing.
CSRF_COOKIE_NAME: Final[str] = "mk_csrf"

#: Which side a cookie opens, written in its token: one put in the place of the other opens nothing.
ADMIN_SCOPE: Final[str] = "admin"
PORTAL_SCOPE: Final[str] = "portal"

#: Session refusals: the first four come with a 401 (no usable session), the
#: others with a 403 (a valid session that may not go there).
NOT_AUTHENTICATED: Final[str] = "not_authenticated"
TOKEN_INVALID: Final[str] = "token_invalid"  # noqa: S105 -- refusal code, not a credential value
USER_NOT_FOUND: Final[str] = "user_not_found"
SESSION_REVOKED: Final[str] = "session_revoked"
PROFILE_MISSING: Final[str] = "profile_missing"
BACKOFFICE_FORBIDDEN: Final[str] = "backoffice_forbidden"
MUST_CHANGE_PASSWORD: Final[str] = "must_change_password"  # noqa: S105 -- refusal code, not a credential value
#: The portal is in maintenance, for its members: the interface shows them the waiting page.
PORTAL_CLOSED: Final[str] = "maintenance"
