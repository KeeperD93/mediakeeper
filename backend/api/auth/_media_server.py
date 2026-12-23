"""The part of the sign-in the media server judges: what it answers, and which tries count."""
import logging

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from constants.security import (
    ACCOUNT_DISABLED,
    ACCOUNT_NOT_LINKED,
    INVALID_CREDENTIALS,
)
from core.account_names import fold_account_name
from models.user import User
from services.portal.emby_auth import (
    AccountInactive,
    AccountNotLinked,
    MediaServerUnavailable,
    authenticate_emby_user,
)
from services.security import ensure_not_blocked

from ._portal import _count_refused_try

logger = logging.getLogger("mediakeeper.api.auth")


async def open_media_server_session(
    db: AsyncSession, name: str, password: str, account: User | None,
    *, remember: bool, admin_guessed: bool, client_ip: str, user_agent: str | None,
) -> dict:
    """The session this password opens on the media server, or the refusal to answer.
    ``account`` is the one that bears the name typed.

    ``admin_guessed``: an administrator's name, with a password that is not their local one.
    That try counts in the admin scope, which only a local success clears: knowing the
    media-server password must not reset it. Accepted by the media server, it counts all the
    same, or a namesake there could try any number of them by changing theirs; but on the
    name alone: at that address, nobody guessed wrong."""
    tracking_name = fold_account_name(name)

    async def count(scope: str, *, on_address: bool = True) -> None:
        await _count_refused_try(db, client_ip, tracking_name, scope, user_agent, on_address=on_address)

    try:
        # Only callers falling into the Emby cascade face portal blocks.
        await ensure_not_blocked(db, client_ip, tracking_name, "portal")
    except HTTPException:
        if admin_guessed:
            await count("admin")
        raise

    try:
        session = await authenticate_emby_user(db, name, password, remember=remember)
    except (AccountInactive, AccountNotLinked) as exc:
        if admin_guessed:
            await count("admin", on_address=False)
        detail = ACCOUNT_DISABLED if isinstance(exc, AccountInactive) else ACCOUNT_NOT_LINKED
        logger.warning("[PORTAL_LOGIN] %s for user=%r from %s", detail, name, client_ip)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail) from exc
    except MediaServerUnavailable as exc:
        if not admin_guessed:
            logger.warning("[PORTAL_LOGIN] %s for user=%r from %s", exc.code, name, client_ip)
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.code) from exc
        # The local password was wrong, and no media server vouched for this try.
        session = None
    if not session:
        await count("admin" if admin_guessed else "portal")
        logger.warning("[PORTAL_LOGIN] Requests failure for user=%r from %s", name, client_ip)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=INVALID_CREDENTIALS)

    if admin_guessed and (account is None or session["user"].id != account.id):
        await count("admin", on_address=False)
    return session
