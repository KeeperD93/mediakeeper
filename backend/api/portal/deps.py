"""Portal auth dependencies: profile loading and role checks."""
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import renew_session_cookies
from constants.auth import MUST_CHANGE_PASSWORD, PORTAL_COOKIE_NAME, PORTAL_SCOPE
from core.database import get_db
from core.i18n import get_request_locale
from core.proxy import get_client_ip
from models.portal.profile import UserProfile
from models.user import User
from services.auth_sessions import load_portal_session, read_session
from services.portal.admin_users_constants import PERMISSION_KEYS, ROLE_ADMIN


async def get_request_lang(locale: str = Depends(get_request_locale)) -> str:
    """Reduce the viewer's locale to ``"fr"`` or ``"en"``.

    The server writes its own texts in these two languages only: generated
    pseudos and the month names of the ranking.
    """
    return "en" if locale == "en" else "fr"


async def _profile_of(
    request: Request, response: Response, db: AsyncSession, *, even_closed: bool,
) -> tuple[User, UserProfile]:
    session = read_session(request.cookies.get(PORTAL_COOKIE_NAME), PORTAL_SCOPE)
    current_user, profile = await load_portal_session(
        db, session, get_client_ip(request), even_closed=even_closed,
    )
    request.state.signed_in_as = current_user.username  # Read by the rate limit.
    renew_session_cookies(request, response, session)
    # As in the backoffice, once the session is known valid: a temporary password
    # opens nothing until it is changed.
    if current_user.must_change_password:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=MUST_CHANGE_PASSWORD)
    return current_user, profile


async def get_current_profile(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> tuple[User, UserProfile]:
    """Returns (User, UserProfile). Refuses if missing, disabled or revoked, to a
    member while the portal is in maintenance, and until a temporary password is
    changed. Some calls renew their session (``RENEWED_BY``).

    Reads the portal-specific ``rq_token`` cookie exclusively, never the admin
    ``mk_token``: the two auth surfaces are kept strictly separate so an admin
    browsing the MediaKeeper UI cannot inadvertently grant themselves portal
    permissions, and vice versa.
    """
    return await _profile_of(request, response, db, even_closed=False)


async def get_profile_even_closed(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> tuple[User, UserProfile]:
    """The same during a maintenance too, for the page that asks members to wait:
    whose account it is, and a name to choose again."""
    return await _profile_of(request, response, db, even_closed=True)


async def require_admin(
    user_profile: tuple[User, UserProfile] = Depends(get_current_profile),
) -> tuple[User, UserProfile]:
    """Requires admin role."""
    user, profile = user_profile
    if profile.role != ROLE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="admin_required",
        )
    return user, profile


def require_permission(key: str):
    """FastAPI dependency factory for the granular permission flags
    introduced by the premium admin "Users" page (migration 035).

    Usage::

        @router.post("", dependencies=[Depends(require_permission("can_portal"))])

    Raises 403 with detail ``permission_denied:<key>`` when the flag is
    off. Admins always pass: they would otherwise lose the ability to fix
    the very flag that locks them out.
    """
    if key not in PERMISSION_KEYS:
        raise ValueError(f"Unknown permission key: {key}")

    async def _check(
        user_profile: tuple[User, UserProfile] = Depends(get_current_profile),
    ) -> tuple[User, UserProfile]:
        user, profile = user_profile
        if profile.role == ROLE_ADMIN:
            return user, profile
        if not bool(getattr(profile, key, False)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"permission_denied:{key}",
            )
        return user, profile

    return _check
