"""A sign-in, from the cookies it gives to its closing.

It gets a random number (``sid``) and keeps the date it was asked at (``iat``). Its cookies
all carry both, renewed or not: closing that number, or whatever the account opened before a
date, closes every copy of them too.
"""
import logging
import secrets
from collections.abc import Collection
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import Exists, delete, exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.auth import (
    ADMIN_SCOPE,
    BACKOFFICE_FORBIDDEN,
    NOT_AUTHENTICATED,
    PORTAL_CLOSED,
    PORTAL_SCOPE,
    PROFILE_MISSING,
    SESSION_REVOKED,
    TOKEN_INVALID,
    USER_NOT_FOUND,
)
from constants.security import (
    ACCOUNT_DISABLED,
    INVALID_CREDENTIALS,
    LOGIN_BLOCKED,
    UNKNOWN_CLIENT_IP,
)
from core.datetimes import assume_utc
from core.security import (
    REMEMBERED_SESSION,
    SHORT_SESSION,
    decode_access_token,
    is_backoffice_admin,
    is_token_valid_for_revocation_pivot,
)
from models.closed_session import ClosedSession
from models.portal.profile import UserProfile
from models.user import User
from services.portal.account_state import has_a_way_in, is_expired, never_let_in
from services.portal.admin_users_constants import ROLE_ADMIN
from services.session_gate import is_address_blocked, is_portal_closed

logger = logging.getLogger("mediakeeper.auth_sessions")

# A visit moves the end of a session, but not at every call: the last one that did has to be
# this old, with "Remember me" and without it.
_RENEWED_EVERY = {True: timedelta(days=1), False: min(timedelta(minutes=5), SHORT_SESSION / 10)}
# A closed sign-in is remembered past the end of its last cookie: the clock of the server may go back.
_CLOSED_MARGIN = timedelta(days=7)


def _refused(code: str, status_code: int = status.HTTP_401_UNAUTHORIZED) -> HTTPException:
    return HTTPException(status_code=status_code, detail=code)


def read_session(token: str | None, scope: str) -> dict:
    """What a cookie of this side says of its session. The two below tell if it still holds."""
    if not token:
        raise _refused(NOT_AUTHENTICATED)
    claims = decode_access_token(token)
    if not claims or claims["scope"] != scope:
        raise _refused(TOKEN_INVALID)
    return claims


def _is_closed(claims: dict) -> Exists:
    """Read along with the account: no call to the database of its own."""
    return exists().where(ClosedSession.sid == claims["sid"])


async def _ensure_not_blocked_there(db: AsyncSession, address: str | None, scope: str) -> None:
    """The session itself stays good: it goes on elsewhere, and here once the block is lifted."""
    if await is_address_blocked(db, address or UNKNOWN_CLIENT_IP, scope):
        raise _refused(LOGIN_BLOCKED)


def _ensure_open(claims: dict, user: User, closed: bool, revoked_at: datetime | None) -> None:
    # The name too: a database put back in time gives the same numbers to other accounts.
    if not user.is_active or user.username != claims["sub"]:
        raise _refused(USER_NOT_FOUND)
    if closed or not is_token_valid_for_revocation_pivot(claims["iat"], revoked_at):
        raise _refused(SESSION_REVOKED)


async def load_admin_session(db: AsyncSession, claims: dict, address: str | None) -> User:
    """Whose session of the backoffice this is, or the refusal of one that opens nothing any
    more, or not from this address. With the one below, the only places that say so, whatever
    reads the cookie."""
    found = (await db.execute(
        select(User, _is_closed(claims)).where(User.id == claims["uid"])
    )).one_or_none()
    if found is None:
        raise _refused(USER_NOT_FOUND)
    user, closed = found
    _ensure_open(claims, user, closed, user.tokens_invalidated_at)
    # An account of the media server alone is stopped at the sign-in: checking its password
    # here would cost a bcrypt at every call.
    if not is_backoffice_admin(user.username):
        raise _refused(BACKOFFICE_FORBIDDEN, status.HTTP_403_FORBIDDEN)
    await _ensure_not_blocked_there(db, address, ADMIN_SCOPE)
    return user


async def load_portal_session(
    db: AsyncSession, claims: dict, address: str | None, *, even_closed: bool = False,
) -> tuple[User, UserProfile]:
    """The same for the portal: a page, a picture, the chat. ``even_closed``: for what its
    members keep during a maintenance."""
    found = (await db.execute(
        select(User, UserProfile, _is_closed(claims))
        .outerjoin(UserProfile, UserProfile.user_id == User.id)
        .where(User.id == claims["uid"])
    )).one_or_none()
    if found is None:
        raise _refused(USER_NOT_FOUND)
    user, profile, closed = found
    _ensure_open(claims, user, closed, profile and profile.tokens_invalidated_at)
    if profile is None:
        raise _refused(PROFILE_MISSING, status.HTTP_403_FORBIDDEN)
    if not has_a_way_in(profile, user.username):
        raise _refused(SESSION_REVOKED)
    if not profile.account_active:
        raise _refused(ACCOUNT_DISABLED, status.HTTP_403_FORBIDDEN)
    # The task that switches the account off may be late, or paused.
    if is_expired(profile):
        raise _refused(ACCOUNT_DISABLED)
    await _ensure_not_blocked_there(db, address, PORTAL_SCOPE)
    if not even_closed and profile.role != ROLE_ADMIN and await is_portal_closed(db):
        raise _refused(PORTAL_CLOSED, status.HTTP_403_FORBIDDEN)
    return user, profile


async def _still_as_read(db: AsyncSession, user: User) -> bool:
    """Hold the account until the commit. False: its password, its last revocation or its
    service changed since this request read it."""
    held = (await db.execute(
        select(User.hashed_password, User.tokens_invalidated_at, User.is_active)
        .where(User.id == user.id)
        .with_for_update(key_share=True)
    )).one_or_none()
    return held is not None and (held.hashed_password, assume_utc(held.tokens_invalidated_at), held.is_active) == (
        user.hashed_password, assume_utc(user.tokens_invalidated_at), user.is_active,
    )


async def lock_account(db: AsyncSession, user: User) -> bool:
    """Hold an account and its profile until the commit, before changing either: no sign-in
    ends meanwhile. Whether the account is still as this request read it.

    The profile first, and both after the links of the media server: met in another order, two
    writers would each wait for the other. Nothing slow is done while they are held."""
    await db.execute(
        select(UserProfile.id).where(UserProfile.user_id == user.id).with_for_update(key_share=True)
    )
    return await _still_as_read(db, user)


async def hold_portal_session(db: AsyncSession, profile: UserProfile) -> None:
    """Hold what the account has open on the portal until the commit, for a write that must not
    outlive it. Refused when it was closed since this request read it."""
    held = (await db.execute(
        select(UserProfile.tokens_invalidated_at).where(UserProfile.id == profile.id).with_for_update(key_share=True)
    )).one_or_none()
    if held is None or assume_utc(held.tokens_invalidated_at) != assume_utc(profile.tokens_invalidated_at):
        await db.rollback()
        raise _refused(SESSION_REVOKED)


async def issue_session(db: AsyncSession, user: User, signed_in_at: datetime, *, remember: bool) -> dict:
    """The claims of a new sign-in, for the caller to commit. ``signed_in_at``: taken before
    the request read anything of the account. ``remember``: what the box of the sign-in says.

    A revocation may be written while the password is being checked. One that takes the
    account first is seen here, and one that comes next is dated after this session. One the
    account was read with, dated after ``signed_in_at``, leaves a session that opens nothing."""
    if not await _still_as_read(db, user) or not is_token_valid_for_revocation_pivot(
        signed_in_at.timestamp(), user.tokens_invalidated_at,
    ):
        user_id = user.id
        await db.rollback()
        logger.warning("[SESSION] Sign-in refused: user_id=%s changed meanwhile", user_id)
        raise _refused(INVALID_CREDENTIALS)
    return renewed({
        "sub": user.username,
        "uid": user.id,
        "sid": secrets.token_urlsafe(16),
        # The fraction is kept (RFC 7519 allows it): a sign-in of the same second as a
        # revocation must still fall before it.
        "iat": signed_in_at.timestamp(),
        "remember": remember,
    })


def _length(claims: dict) -> timedelta:
    return REMEMBERED_SESSION if claims["remember"] else SHORT_SESSION


def renewed(claims: dict) -> dict:
    """The same session with a new end, the only thing that ever moves."""
    return {**claims, "exp": int((datetime.now(UTC) + _length(claims)).timestamp())}


def is_due_for_renewal(claims: dict) -> bool:
    given_at = datetime.fromtimestamp(claims["exp"], UTC) - _length(claims)
    return datetime.now(UTC) - given_at > _RENEWED_EVERY[claims["remember"]]


async def revoke_sessions(
    db: AsyncSession, user: User, scopes: Collection[str] = (ADMIN_SCOPE, PORTAL_SCOPE), *, only_sign_out: bool = False,
) -> datetime:
    """Close everything the account has open on these sides, at a date the caller commits.
    Call it before changing the account or its profile (``lock_account``).

    ``only_sign_out``: nothing else changes. An account never let in then gets no date on the
    portal, where nobody is signed in: the sign-in page goes on answering as to a wrong password."""
    await lock_account(db, user)
    revoked_at = datetime.now(UTC)
    if ADMIN_SCOPE in scopes:
        user.tokens_invalidated_at = revoked_at
    if PORTAL_SCOPE in scopes:
        # Read again now that it is held: an administrator may have just let somebody in.
        account = (await db.execute(
            select(UserProfile, User).join(User, User.id == UserProfile.user_id)
            .where(User.id == user.id).execution_options(populate_existing=True)
        )).one_or_none()
        if account and not (only_sign_out and never_let_in(*account)):
            account[0].tokens_invalidated_at = revoked_at
    return revoked_at


async def close_sessions(db: AsyncSession, *tokens: str | None) -> None:
    """Close for good the sign-ins these cookies come from, for the caller to commit. A cookie
    past its end counts: a copy of it may have been renewed elsewhere."""
    now, ends = datetime.now(UTC), {}
    for token in filter(None, tokens):
        if claims := decode_access_token(token, whatever_its_dates=True):
            end = max(now + _length(claims), datetime.fromtimestamp(claims["exp"], UTC))
            ends[claims["sid"]] = max(end, ends.get(claims["sid"], end))
    # In one order, or two requests closing the same two would each wait for the other.
    for sid in sorted(ends):
        try:
            async with db.begin_nested():
                db.add(ClosedSession(sid=sid, expires_at=ends[sid] + _CLOSED_MARGIN))
                await db.flush()
        except IntegrityError:
            logger.debug("[SESSION] Already closed")
    await db.execute(delete(ClosedSession).where(ClosedSession.expires_at < now))
