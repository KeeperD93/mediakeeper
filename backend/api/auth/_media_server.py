"""The part of the sign-in the media server judges: what it answers, and which tries count."""
import asyncio
import logging
from functools import partial

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from constants.security import (
    ACCOUNT_DISABLED,
    ACCOUNT_NOT_LINKED,
    INVALID_CREDENTIALS,
    SIGN_IN_SCOPES,
)
from core.account_names import fold_account_name
from core.database import release_connection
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

# How many passwords the media server judges at once. A turn lasts until a refused one is
# counted: of a burst on one name, those still waiting meet its block and are not judged.
# Five of the ways to the media server (``http_client``) are left to everything else.
SIGN_INS_AT_ONCE = 15
_turns = asyncio.Semaphore(SIGN_INS_AT_ONCE)


async def _ensure_open(
    db: AsyncSession, client_ip: str, name: str, user_agent: str | None, *, admin_guessed: bool,
) -> None:
    """Asked when the turn of this try comes, then once the media server has answered: a block
    may have come meanwhile."""
    try:
        for scope in SIGN_IN_SCOPES:
            await ensure_not_blocked(db, client_ip, name, scope)
    except HTTPException:
        if admin_guessed:
            await _count_refused_try(db, client_ip, name, "admin", user_agent)
        raise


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

    ensure_open = partial(_ensure_open, db, client_ip, tracking_name, user_agent, admin_guessed=admin_guessed)
    await release_connection(db)  # a turn may be long to come
    async with _turns:
        # Only callers falling into the Emby cascade face portal blocks.
        await ensure_open()
        try:
            session = await authenticate_emby_user(db, name, password, remember=remember, ask_again=ensure_open)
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
