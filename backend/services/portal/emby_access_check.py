"""Members the media server no longer lets in: what they have open here closes too. And what this
side knows of who is disabled there (``emby_is_disabled``) is brought in line.

Only their sessions, and the notifications of their phones: the account stays as it is, and the
media server refuses its password from then on. One that lets them in again changes nothing
here, they sign in.

A user blocked there says so. One who is missing proves little: a media server set up again, or
another one behind the address, knows nobody. So the others have to be there, the server has to
say it does not know this one, and to have said it at the check before. In doubt, nobody is
signed out.
"""
import logging
from datetime import UTC, datetime
from time import monotonic
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from core.datetimes import assume_utc
from core.security import has_backoffice_access
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription
from models.user import User
from services.auth_sessions import lock_account, revoke_sessions
from services.emby.users import is_emby_user_gone, list_emby_users
from services.portal.account_state import in_service, is_expired, opens_by_link
from services.settings import get_active_media_source

from .admin_users_audit import record_audit
from .admin_users_constants import (
    ACTION_USER_EMBY_ACCESS_CLOSED,
    EMBY_USER_BLOCKED,
    EMBY_USER_REMOVED,
)
from .emby_link_holders import Account, load_accounts

logger = logging.getLogger("mediakeeper.portal.emby_access")

# Who was missing at the last check, and from which server. One process runs the tasks.
_missing: tuple[str, frozenset[str]] = ("", frozenset())
# Who was blocked with a lockout on them: its date, and when a check first saw it.
_lockouts: dict[str, tuple[Any, float]] = {}
# A lockout lasts about a minute, and has a new date each time.
_LOCKOUT_OVER_SECONDS = 600


def _may_be_signed_in(account: Account) -> bool:
    """Not since its sessions were last closed, by the check before for one: closed once,
    until somebody signs in again."""
    profile = account.profile
    seen: list[datetime] = [at for at in (assume_utc(profile.last_login_at), assume_utc(profile.last_seen_at)) if at]
    closed_at = assume_utc(profile.tokens_invalidated_at)
    return bool(seen) and (closed_at is None or max(seen) > closed_at)


def _enters_by_the_media_server(account: Account) -> bool:
    """An administrator with a password of their own does not depend on it."""
    user = account.user
    return account.keeps_its_link and not has_backoffice_access(
        user.username, user.hashed_password, is_active=user.is_active,
    )


def _is_blocked(emby_user: dict[str, Any]) -> bool:
    """Blocked there by somebody. A few wrong passwords lock a user out too, for a moment, and
    the media server may say it the same way: whoever has such a lockout on them is only taken
    for blocked once it is long over."""
    emby_user_id, policy = emby_user["Id"], emby_user.get("Policy") or {}
    locked_out, blocked = policy.get("LockedOutDate"), policy.get("IsDisabled") is True
    if not (blocked and locked_out):
        _lockouts.pop(emby_user_id, None)
        return blocked
    date, seen_at = _lockouts.get(emby_user_id, (None, 0.0))
    if date != locked_out:
        _lockouts[emby_user_id] = (locked_out, monotonic())
        return False
    return monotonic() - seen_at > _LOCKOUT_OVER_SECONDS


def _copy_is_followed(account: Account, linked: set[str]) -> bool:
    """Not once the access is over: one opened again there by hand would be closed once more. Nor
    when nobody enters the account and its user there is a member's too: its end would close them."""
    profile = account.profile
    return (
        opens_by_link(profile, account.user.username) and not profile.deleted_at and not is_expired(profile)
        and (account.keeps_its_link or profile.emby_user_id not in linked)
    )


async def check_emby_accounts(db: AsyncSession) -> dict[str, int]:
    """Sign out the members blocked on the media server, and those removed from it."""
    global _missing
    known_missing, _missing = _missing, ("", frozenset())  # A check that says nothing forgets them.
    address = ((await get_active_media_source(db)) or {}).get("url") or ""
    everybody = await load_accounts(db)
    accounts = [account for account in everybody if account.keeps_its_link]
    linked = {account.profile.emby_user_id for account in accounts}
    concerned = {
        account.user.id: account.profile.emby_user_id for account in accounts
        if _may_be_signed_in(account) and _enters_by_the_media_server(account)
    }
    copies = {
        account.user.id: (account.profile.emby_user_id, account.profile.emby_is_disabled)
        for account in everybody if _copy_is_followed(account, linked)
    }
    await release_connection(db)
    # Empty as well when the server does not answer, or answers something else.
    listed = {user["Id"]: user for user in await list_emby_users(db) if user.get("Id")}
    if not listed:
        return {"checked": 0, "signed_out": 0}

    followed = linked | {emby_user_id for emby_user_id, _ in copies.values()}
    blocked = {emby_user_id: _is_blocked(listed[emby_user_id]) for emby_user_id in followed & listed.keys()}
    reasons, missing = {}, set()
    for user_id, emby_user_id in concerned.items():
        if emby_user_id in listed:
            if blocked[emby_user_id]:
                reasons[user_id] = EMBY_USER_BLOCKED
            continue
        others = linked - {emby_user_id}
        there = len(others & listed.keys())
        if there and 2 * there > len(others) and await is_emby_user_gone(db, emby_user_id):
            missing.add(emby_user_id)
            if address == known_missing[0] and emby_user_id in known_missing[1]:
                reasons[user_id] = EMBY_USER_REMOVED
    _missing = (address, frozenset(missing))

    signed_out = 0
    for user_id, reason in reasons.items():
        try:
            signed_out += await _sign_out(db, user_id, concerned[user_id], reason)
        except Exception as exc:
            logger.error("[EMBY_ACCESS] user_id=%s not signed out: %s", user_id, exc)
            await db.rollback()
    await _bring_in_line(db, copies, {
        # Disabled and not taken for blocked: locked out for a moment, perhaps. That tells nothing,
        # and neither does a user listed without a policy.
        emby_user_id: is_blocked for emby_user_id, is_blocked in blocked.items()
        if is_blocked or (listed[emby_user_id].get("Policy") or {}).get("IsDisabled") is False
    })
    return {"checked": len(concerned), "signed_out": signed_out}


async def _bring_in_line(
    db: AsyncSession, copies: dict[int, tuple[str | None, bool | None]], known: dict[str, bool],
) -> None:
    """Write who is disabled there where this side had it wrong, unless the access ended, or somebody
    changed the link or this very copy, while the media server was asked."""
    for user_id, (emby_user_id, copy) in copies.items():
        if emby_user_id is None or known.get(emby_user_id, bool(copy)) is bool(copy):
            continue
        await db.execute(
            update(UserProfile)
            .where(
                UserProfile.user_id == user_id, UserProfile.emby_user_id == emby_user_id,
                UserProfile.emby_is_disabled.is_(copy),
                or_(UserProfile.access_end_date.is_(None), UserProfile.access_end_date > datetime.now(UTC)),
            )
            .values(emby_is_disabled=known[emby_user_id])
            .execution_options(synchronize_session=False)
        )
        # One at a time: whoever writes to several accounts holds them in an order of their own.
        await db.commit()


async def _sign_out(db: AsyncSession, user_id: int, emby_user_id: str, reason: str) -> bool:
    user = await db.get(User, user_id)
    if user is None:
        return False
    await lock_account(db, user)
    # Read again: the link may have changed hands while the media server was asked.
    await db.refresh(user)
    profile = await db.scalar(
        select(UserProfile).where(UserProfile.user_id == user_id).execution_options(populate_existing=True)
    )
    if profile is None or profile.emby_user_id != emby_user_id or not in_service(profile, user):
        await db.commit()
        return False
    await revoke_sessions(db, user)
    await db.execute(delete(PushSubscription).where(PushSubscription.user_id == user_id))
    await record_audit(
        db, admin_user_id=None, target_user_id=user_id, action=ACTION_USER_EMBY_ACCESS_CLOSED,
        payload={"reason": reason}, commit=False,
    )
    await db.commit()
    logger.info("[EMBY_ACCESS] user_id=%s signed out: %s on the media server", user_id, reason)
    return True
