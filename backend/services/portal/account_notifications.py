"""What a member is told about their own account.

The two that hang on a sign-in run detached, on a session of their own: the
answer to a sign-in neither waits for them nor shows what came of them. No
address is ever written down: a browser and a system are what an owner can
recognise.
"""
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.daily_digest import EXPIRY_WARNING_DAYS
from constants.notifications import (
    NOTIF_ACCESS_ENDING,
    NOTIF_NEW_DEVICE,
    NOTIF_SIGN_IN_REFUSED,
)
from constants.security import SIGN_IN_SCOPES
from core.account_names import fold_account_name
from core.async_utils import safe_create_task
from core.database import AsyncSessionLocal
from core.datetimes import assume_utc
from core.instance_role import unattended_work
from models.portal.account_sign_in import AccountSignIn
from models.portal.event import MKNotification
from models.portal.profile import UserProfile
from models.security import SecurityAttempt
from models.user import User
from services.account_lookup import spellings_of
from services.instance_time import get_instance_zone, to_local
from services.portal import notifications as notifs
from services.portal.account_state import ACTIVE_ACCOUNT
from services.portal.daily_digest_account import expiry
from services.portal.push import device_label

logger = logging.getLogger("mediakeeper.portal.account_notifications")

# An attack that goes on blocks the name again every ten minutes: its owner is
# told once a day, not once per block, on a line they cannot turn off.
REFUSED_TRIES_QUIET: Final[timedelta] = timedelta(days=1)

# How many days before an access ends its owner is told, once for each.
ENDING_MILESTONES: Final[tuple[int, ...]] = (EXPIRY_WARNING_DAYS, 7, 1)
# Not before this hour of the instance's clock: nobody is woken up for a date.
ENDING_NOTICE_HOUR: Final[int] = 10


def announce_sign_in(user_id: int, attempt_id: int, last_agent: str | None) -> None:
    """Have the owner told if the sign-in just logged came from a new device.

    ``last_agent`` is what the browser of the sign-in before announced."""
    _detach(tell_of_new_device, user_id, attempt_id, last_agent)


def announce_refused_tries(name: str) -> None:
    """Have the owner of a name that just got blocked told, if it has one."""
    _detach(tell_of_refused_tries, name)


def _detach(tell: Callable[..., Awaitable[bool]], *args: int | str | None) -> None:
    async def run() -> None:
        async with AsyncSessionLocal() as db:
            await tell(db, *args)

    # Trying to sign in asks for no notification: a test instance keeps it on the bell.
    with unattended_work():
        safe_create_task(run(), name=f"portal.{tell.__name__}", logger=logger)


def _device(agent: str | None) -> str:
    return device_label(agent) or ""


async def _known(db: AsyncSession, user_id: int) -> set[tuple[str, str | None]]:
    """The names and devices this account signed in with."""
    rows = await db.execute(
        select(AccountSignIn.name, AccountSignIn.device).where(AccountSignIn.user_id == user_id)
    )
    return {(name, device) for name, device in rows}


async def _known_from_the_log(
    db: AsyncSession, user: User, attempt: SecurityAttempt, last_agent: str | None,
) -> set[tuple[str, str]]:
    """The same for an account nothing was kept of yet, from what is left of the
    sign-in log and the browser its profile remembers. A line older than the
    account is that of whoever had its name before."""
    sign_ins = (
        SecurityAttempt.scope.in_(SIGN_IN_SCOPES),
        SecurityAttempt.success == 1,
        SecurityAttempt.created_at >= user.created_at,
        SecurityAttempt.id < attempt.id,
    )
    names = [
        spelling for name in (user.username, attempt.username)
        for spelling in await spellings_of(db, name, SecurityAttempt.username, *sign_ins)
    ]
    lines = await db.execute(
        select(SecurityAttempt.username, SecurityAttempt.user_agent)
        .where(SecurityAttempt.username.in_(names), *sign_ins)
        .distinct()
    )
    known = {(fold_account_name(name), _device(agent)) for name, agent in lines}
    if last_agent:
        known.add((fold_account_name(user.username), _device(last_agent)))
    return known


async def tell_of_new_device(
    db: AsyncSession, user_id: int, attempt_id: int, last_agent: str | None = None,
) -> bool:
    """Tell an account it was just signed in to from a device it never used.

    A device is a browser and a system, never an address, which changes on its
    own. An account's first sign-in has nothing to be compared with: it says
    nothing.
    """
    attempt = await db.get(SecurityAttempt, attempt_id)
    this_one = (attempt.username, _device(attempt.user_agent))
    if this_one in await _known(db, user_id):
        return False

    # Two sign-ins at once from the same device: the second waits here, then
    # finds what the first one wrote.
    user = await db.get(User, user_id, with_for_update={"key_share": True})
    kept = await _known(db, user_id)
    known = kept or await _known_from_the_log(db, user, attempt, last_agent)
    db.add_all(
        AccountSignIn(user_id=user_id, name=name, device=device)
        for name, device in (known | {this_one}) - kept
    )
    is_new = bool(known) and this_one[1] not in {device for _, device in known}
    if is_new:
        await notifs.create(db, user_id, NOTIF_NEW_DEVICE, {"device": this_one[1]})
    await db.commit()
    return is_new


async def forget_devices(db: AsyncSession, user: User) -> None:
    """Every device is a stranger again: one of them may be why the password was reset.

    A row without any stays behind, for the next sign-in to differ from: with
    nothing at all it would pass for the account's first, or be looked up in the log.
    """
    await db.execute(delete(AccountSignIn).where(AccountSignIn.user_id == user.id))
    db.add(AccountSignIn(user_id=user.id, name=fold_account_name(user.username), device=None))


async def _owners_of(db: AsyncSession, name: str) -> list[int]:
    """The live accounts a sign-in under ``name`` would open: those that carry it,
    and those that signed in with it, the media server knowing them by it. A name
    used before the account that carries it even existed has changed hands since."""
    accounts = await db.execute(
        select(User.id, User.username, User.created_at).where(ACTIVE_ACCOUNT)
    )
    folded = fold_account_name(name)
    carry_it = {
        user_id: assume_utc(created_at) for user_id, username, created_at in accounts
        if fold_account_name(username) == folded
    }
    taken_at = max((at for at in carry_it.values() if at), default=None)
    uses = await db.execute(
        select(AccountSignIn.user_id, AccountSignIn.first_seen_at)
        .join(User, User.id == AccountSignIn.user_id)
        .where(AccountSignIn.name == name, ACTIVE_ACCOUNT)
    )
    used_it = {
        user_id for user_id, seen_at in uses if not taken_at or assume_utc(seen_at) >= taken_at
    }
    return sorted(carry_it.keys() | used_it)


async def tell_of_refused_tries(db: AsyncSession, name: str) -> bool:
    """Tell the owner of ``name`` that sign-ins to their account were refused."""
    told = False
    for user_id in await _owners_of(db, name):
        # Two blocks at once on the same name: the second waits, then reads.
        await db.execute(
            select(User.id).where(User.id == user_id).with_for_update(key_share=True)
        )
        quiet_from = datetime.now(UTC) - REFUSED_TRIES_QUIET
        if await notifs.told_since(db, user_id, NOTIF_SIGN_IN_REFUSED, quiet_from):
            continue
        await notifs.create(db, user_id, NOTIF_SIGN_IN_REFUSED)
        told = True
    await db.commit()
    return told


async def _milestones_told(db: AsyncSession, user_ids: list[int]) -> dict[tuple[int, str], int]:
    """The closest milestone each of these accounts heard, per end of access."""
    rows = await db.execute(
        select(MKNotification.user_id, MKNotification.payload).where(
            MKNotification.user_id.in_(user_ids), MKNotification.type == NOTIF_ACCESS_ENDING,
        )
    )
    told: dict[tuple[int, str], int] = {}
    for user_id, payload in rows:
        key = (user_id, payload["ends_at"])
        told[key] = min(payload["milestone"], told.get(key, payload["milestone"]))
    return told


async def warn_of_ending_access(db: AsyncSession) -> int:
    """Tell whoever's access ends within a milestone they have not heard yet.

    What was said is read back from the bell, which keeps its rows far longer
    than the first milestone looks ahead. The end itself is part of it: an
    access that is extended starts its milestones over.
    """
    now = datetime.now(UTC)
    zone = await get_instance_zone(db)
    if to_local(now, zone).hour < ENDING_NOTICE_HOUR:
        return 0
    # Locked: a second process waits, then reads what this one said.
    profiles = (await db.scalars(
        select(UserProfile)
        .join(User, User.id == UserProfile.user_id)
        .where(
            ACTIVE_ACCOUNT,
            UserProfile.account_active.is_(True),
            UserProfile.access_end_date > now,
            UserProfile.access_end_date <= now + timedelta(days=max(ENDING_MILESTONES) + 1),
        )
        .order_by(UserProfile.user_id)
        .with_for_update(of=UserProfile)
    )).all()
    if not profiles:
        return 0

    heard = await _milestones_told(db, [profile.user_id for profile in profiles])
    told = 0
    for profile in profiles:
        ending = expiry(profile, now=now, zone=zone)
        if ending is None:
            continue
        milestone = min(m for m in ENDING_MILESTONES if ending["days_left"] <= m)
        if heard.get((profile.user_id, ending["ends_at"]), milestone + 1) <= milestone:
            continue
        await notifs.create(
            db, profile.user_id, NOTIF_ACCESS_ENDING, {**ending, "milestone": milestone},
        )
        told += 1
    await db.commit()
    return told
