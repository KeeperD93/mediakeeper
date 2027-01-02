"""The rows of the push boxes: saving one, forgetting one, listing an account's.

A device's address is unique across the whole table, not per account: a browser
hands the same address to whoever is signed in. So saving reassigns the row to
the account that asks, which is what a shared computer expects — the person
signed in now is the one its notifications are for.
"""
import logging
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.push import (
    ASIDE_SECONDS,
    DEVICES_PER_ACCOUNT,
    GONE,
    SENT,
    TIMED_OUT,
    TIMEOUTS_BEFORE_ASIDE,
)
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription
from models.user import User
from services.portal.account_state import ACTIVE_ACCOUNT, has_a_way_in
from services.portal.push._keys import account_mark, read_keys

logger = logging.getLogger("mediakeeper.portal.push")

# Closing what an account has open, for whatever reason, silences the devices held until then,
# a lost phone among them. ``release_device`` brings one back.
_SIGNED_IN = or_(
    UserProfile.tokens_invalidated_at.is_(None),
    PushSubscription.created_at > UserProfile.tokens_invalidated_at,
)


async def save_device(
    db: AsyncSession,
    user_id: int,
    *,
    endpoint: str,
    p256dh: str,
    auth: str,
    label: str | None,
) -> None:
    """Hold this device for ``user_id``, replacing whatever held its address.

    The insert races against another tab of the same browser subscribing at the
    same moment: a SAVEPOINT keeps the failed insert from poisoning the session,
    and the update that follows settles both.
    """
    now = datetime.now(timezone.utc)
    try:
        async with db.begin_nested():
            db.add(
                PushSubscription(
                    user_id=user_id,
                    endpoint=endpoint,
                    p256dh=p256dh,
                    auth=auth,
                    device_label=label,
                    created_at=now,
                )
            )
            await db.flush()
    except IntegrityError:
        # Another tab, or another account on the same browser, already holds
        # this address: take it over rather than pile a duplicate on it. What it
        # came to under another account is not held against this one.
        same = PushSubscription.user_id == user_id
        await db.execute(
            update(PushSubscription)
            .where(PushSubscription.endpoint == endpoint)
            .values(
                user_id=user_id, p256dh=p256dh, auth=auth, device_label=label, created_at=now,
                timeouts=case((same, PushSubscription.timeouts), else_=0),
                aside_until=case((same, PushSubscription.aside_until), else_=None),
            )
            .execution_options(synchronize_session="fetch")
        )
    await _keep_the_latest(db, user_id, endpoint)


async def _keep_the_latest(db: AsyncSession, user_id: int, endpoint: str) -> None:
    """Hold an account to its number of devices: the one just saved, then those
    that took a message last. The others are browsers long gone."""
    others = (
        select(PushSubscription.id)
        .where(PushSubscription.user_id == user_id, PushSubscription.endpoint != endpoint)
        .order_by(PushSubscription.last_seen_at.desc(), PushSubscription.id.desc())
    )
    extra = (await db.scalars(others.offset(DEVICES_PER_ACCOUNT - 1))).all()
    if extra:
        await db.execute(delete(PushSubscription).where(PushSubscription.id.in_(extra)))


async def forget_device(db: AsyncSession, user_id: int, *, endpoint: str) -> bool:
    """Drop this account's device. False when it holds no such address."""
    result = await db.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user_id,
            PushSubscription.endpoint == endpoint,
        )
    )
    return bool(result.rowcount)


async def holds_device(db: AsyncSession, user_id: int, *, endpoint: str) -> bool:
    """Whether the device at this address gets the notifications of this account."""
    return await db.scalar(
        select(PushSubscription.id)
        .outerjoin(UserProfile, UserProfile.user_id == PushSubscription.user_id)
        .where(PushSubscription.user_id == user_id, PushSubscription.endpoint == endpoint, _SIGNED_IN)
    ) is not None


async def release_device(
    db: AsyncSession, *, endpoint: str, unless_held_by: int | None = None,
) -> str | None:
    """Drop the device at this address, whoever holds it: only the browser knows its own
    address. The mark of whoever held it comes back, for the browser to know them
    again; ``None`` when nobody did, or when ``unless_held_by`` does: signed in here, they
    get their notifications again if closing their sessions had silenced this device."""
    holder = await db.scalar(
        select(PushSubscription.user_id).where(PushSubscription.endpoint == endpoint)
    )
    if holder is None:
        return None
    if holder == unless_held_by:
        closed_at = select(UserProfile.tokens_invalidated_at).where(UserProfile.user_id == holder)
        await db.execute(
            update(PushSubscription)
            .where(PushSubscription.endpoint == endpoint, PushSubscription.user_id == holder)
            .where(PushSubscription.created_at <= closed_at.scalar_subquery())
            .values(created_at=datetime.now(timezone.utc))
            .execution_options(synchronize_session=False)
        )
        return None
    # Of this account alone: another one may take the address over meanwhile.
    if not await forget_device(db, holder, endpoint=endpoint):
        return None
    keys = await read_keys(db)
    return account_mark(keys, holder) if keys else None


async def devices_of(db: AsyncSession, user_id: int) -> list[PushSubscription]:
    """Every device this account gets its notifications on, oldest first: not one silenced
    with its session, until its owner is back on it."""
    result = await db.execute(
        select(PushSubscription)
        .outerjoin(UserProfile, UserProfile.user_id == PushSubscription.user_id)
        .where(PushSubscription.user_id == user_id, _SIGNED_IN)
        .order_by(PushSubscription.id)
    )
    return list(result.scalars().all())


async def ready_devices(
    db: AsyncSession, user_ids: Iterable[int], *, signed_out: bool = False,
) -> dict[int, list[PushSubscription]]:
    """The devices of these accounts a message can go to now, by account: none for
    an account closed since or that nothing signs in to any more, and none of those set aside.
    Nor those ``signed_out``, unless asked."""
    rows = await db.execute(
        select(PushSubscription, UserProfile, User.username)
        .join(User, User.id == PushSubscription.user_id)
        .outerjoin(UserProfile, UserProfile.user_id == PushSubscription.user_id)
        .where(
            or_(_SIGNED_IN, signed_out),
            PushSubscription.user_id.in_(set(user_ids)),
            ACTIVE_ACCOUNT,
            or_(
                PushSubscription.aside_until.is_(None),
                PushSubscription.aside_until <= datetime.now(timezone.utc),
            ),
        )
        .order_by(PushSubscription.id)
    )
    devices: dict[int, list[PushSubscription]] = {}
    for device, profile, username in rows:
        if profile is None or has_a_way_in(profile, username):
            devices.setdefault(device.user_id, []).append(device)
    return devices


async def forget_device_by_id(db: AsyncSession, user_id: int, *, device_id: int) -> bool:
    """Drop one of this account's devices, picked from its own list.

    False when the account holds no such device, which is also the answer when
    the device belongs to somebody else: one account learns nothing of another's.
    """
    result = await db.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user_id,
            PushSubscription.id == device_id,
        )
    )
    return bool(result.rowcount)


async def record_outcomes(db: AsyncSession, outcomes: Iterable[tuple[str, str]]) -> None:
    """Write down what came of each send, as ``(address, outcome)`` pairs.

    One that took its message has its date moved on, without which the person
    would read the day it subscribed; one its service reported gone is forgotten,
    whoever holds it; a failure is kept for the administrator's screen; and one
    that timed out too many times in a row is set aside.
    """
    by_outcome: dict[str, set[str]] = {}
    for endpoint, outcome in outcomes:
        by_outcome.setdefault(outcome, set()).add(endpoint)
    now = datetime.now(timezone.utc)

    if gone := by_outcome.pop(GONE, None):
        await db.execute(delete(PushSubscription).where(PushSubscription.endpoint.in_(gone)))
        logger.info("[PUSH] Dropped %d device(s) reported gone", len(gone))
    if reached := by_outcome.pop(SENT, None):
        await _stamp(db, reached, last_seen_at=now, timeouts=0, aside_until=None)
    if timed_out := by_outcome.pop(TIMED_OUT, None):
        in_a_row = PushSubscription.timeouts + 1
        await _stamp(
            db, timed_out, last_error_at=now, timeouts=in_a_row,
            aside_until=case(
                (in_a_row >= TIMEOUTS_BEFORE_ASIDE, now + timedelta(seconds=ASIDE_SECONDS)),
                else_=None,
            ),
        )
    if failed := set().union(*by_outcome.values()):
        await _stamp(db, failed, last_error_at=now)


async def _stamp(db: AsyncSession, endpoints: set[str], **values: object) -> None:
    await db.execute(
        update(PushSubscription)
        .where(PushSubscription.endpoint.in_(endpoints))
        .values(**values)
        .execution_options(synchronize_session="fetch")
    )


async def fleet_overview(db: AsyncSession) -> tuple[int, datetime | None]:
    """How many devices the whole instance holds, and the latest failure of any.

    Read by the administrator's screen: on an instance where nothing arrives,
    these two say whether anyone subscribed at all and whether sending is what
    broke.
    """
    row = (await db.execute(
        select(func.count(PushSubscription.id), func.max(PushSubscription.last_error_at))
    )).one()
    return int(row[0] or 0), row[1]
