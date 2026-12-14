"""The rows of the push boxes: saving one, forgetting one, listing an account's.

A device's address is unique across the whole table, not per account: a browser
hands the same address to whoever is signed in. So saving reassigns the row to
the account that asks, which is what a shared computer expects — the person
signed in now is the one its notifications are for.
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.push_subscription import PushSubscription

logger = logging.getLogger("mediakeeper.portal.push")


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
    try:
        async with db.begin_nested():
            db.add(
                PushSubscription(
                    user_id=user_id,
                    endpoint=endpoint,
                    p256dh=p256dh,
                    auth=auth,
                    device_label=label,
                )
            )
            await db.flush()
    except IntegrityError:
        # Another tab, or another account on the same browser, already holds
        # this address: take it over rather than pile a duplicate on it.
        await db.execute(
            update(PushSubscription)
            .where(PushSubscription.endpoint == endpoint)
            .values(user_id=user_id, p256dh=p256dh, auth=auth, device_label=label)
            .execution_options(synchronize_session="fetch")
        )


async def forget_device(db: AsyncSession, user_id: int, *, endpoint: str) -> bool:
    """Drop this account's device. False when it holds no such address."""
    result = await db.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user_id,
            PushSubscription.endpoint == endpoint,
        )
    )
    return bool(result.rowcount)


async def devices_of(db: AsyncSession, user_id: int) -> list[PushSubscription]:
    """Every device this account turned notifications on for, oldest first."""
    result = await db.execute(
        select(PushSubscription)
        .where(PushSubscription.user_id == user_id)
        .order_by(PushSubscription.id)
    )
    return list(result.scalars().all())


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


async def drop_gone_device(db: AsyncSession, *, endpoint: str) -> None:
    """Forget a device its push service reported gone, whoever holds it."""
    await db.execute(
        delete(PushSubscription).where(PushSubscription.endpoint == endpoint)
    )
    logger.info("[PUSH] Dropped a device its service reported gone")


async def stamp_reached(db: AsyncSession, endpoints: list[str]) -> None:
    """Mark these devices as having just taken a message.

    Without it the column would keep the day the device subscribed and the
    person would read a date that says nothing about their notifications.
    """
    if not endpoints:
        return
    await db.execute(
        update(PushSubscription)
        .where(PushSubscription.endpoint.in_(endpoints))
        .values(last_seen_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session="fetch")
    )


async def stamp_failed(db: AsyncSession, endpoints: list[str]) -> None:
    """Mark these devices as having refused a message, for the admin screen."""
    if not endpoints:
        return
    await db.execute(
        update(PushSubscription)
        .where(PushSubscription.endpoint.in_(endpoints))
        .values(last_error_at=datetime.now(timezone.utc))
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
