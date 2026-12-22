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

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.daily_digest import EXPIRY_WARNING_DAYS
from constants.notifications import (
    NOTIF_ACCESS_ENDING,
    NOTIF_NEW_DEVICE,
    NOTIF_SIGN_IN_REFUSED,
)
from constants.security import SIGN_IN_SCOPES
from core.async_utils import safe_create_task
from core.database import AsyncSessionLocal
from models.portal.event import MKNotification
from models.portal.profile import UserProfile
from models.security import SecurityAttempt
from models.user import User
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


def announce_sign_in(user_id: int, attempt_id: int) -> None:
    """Have the owner told if the sign-in just logged came from a new device."""
    _detach(tell_of_new_device, user_id, attempt_id)


def announce_refused_tries(name: str) -> None:
    """Have the owner of a name that just got blocked told, if it has one."""
    _detach(tell_of_refused_tries, name)


def _detach(tell: Callable[..., Awaitable[bool]], *args: int | str) -> None:
    async def run() -> None:
        async with AsyncSessionLocal() as db:
            await tell(db, *args)

    safe_create_task(run(), name=f"portal.{tell.__name__}", logger=logger)


async def _devices_before(db: AsyncSession, attempt: SecurityAttempt, username: str) -> set[str | None]:
    """The devices this account signed in from before ``attempt``.

    Read under the account's name and under the one just typed, which the
    media server may know it by.
    """
    agents = await db.scalars(
        select(SecurityAttempt.user_agent)
        .where(
            SecurityAttempt.username.in_({username.lower(), attempt.username}),
            SecurityAttempt.scope.in_(SIGN_IN_SCOPES),
            SecurityAttempt.success == 1,
            SecurityAttempt.id < attempt.id,
        )
        .distinct()
    )
    return {device_label(agent) for agent in agents}


async def tell_of_new_device(db: AsyncSession, user_id: int, attempt_id: int) -> bool:
    """Tell an account it was just signed in to from a device it never used.

    A device is a browser and a system, never an address, which changes on its
    own. An account's first sign-in has nothing to be compared with: it says
    nothing.
    """
    attempt = await db.get(SecurityAttempt, attempt_id)
    username = await db.scalar(select(User.username).where(User.id == user_id))
    device = device_label(attempt.user_agent)
    known = await _devices_before(db, attempt, username)
    if not known or device in known:
        return False

    # Two sign-ins at once from the same device: the second waits here, then
    # finds what the first one wrote.
    await db.execute(select(User.id).where(User.id == user_id).with_for_update())
    told = await db.scalars(
        select(MKNotification.payload).where(
            MKNotification.user_id == user_id, MKNotification.type == NOTIF_NEW_DEVICE,
        )
    )
    if any(payload["device"] == device for payload in told):
        return False
    await notifs.create(db, user_id, NOTIF_NEW_DEVICE, {"device": device})
    await db.commit()
    return True


async def tell_of_refused_tries(db: AsyncSession, name: str) -> bool:
    """Tell the owner of ``name`` that sign-ins to their account were refused."""
    user_id = await db.scalar(
        select(User.id).where(func.lower(User.username) == name, ACTIVE_ACCOUNT).with_for_update()
    )
    if user_id is None:
        return False
    quiet_from = datetime.now(UTC) - REFUSED_TRIES_QUIET
    if await notifs.told_since(db, user_id, NOTIF_SIGN_IN_REFUSED, quiet_from):
        return False
    await notifs.create(db, user_id, NOTIF_SIGN_IN_REFUSED)
    await db.commit()
    return True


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
