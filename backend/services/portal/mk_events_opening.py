"""Telling the guests of an event that its cinema room has just opened.

The room opens a fixed quarter of an hour before the start, so the opening is
also the reminder: one notification says both, where two would have landed
within minutes of each other at every event.
"""
import logging
from datetime import datetime, timedelta, timezone
from functools import partial

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_EVENT_ROOM_OPEN
from core.async_utils import each_in_turn
from models.portal.event import (
    EventStatus,
    InvitationStatus,
    MKEvent,
    MKEventInvitation,
)
from models.user import User
from services.portal import notifications as notifs
from services.portal.account_state import ACTIVE_ACCOUNT
from services.portal.mk_events_utils import ROOM_OPEN_BEFORE_MIN, is_currently_in_room

logger = logging.getLogger("mediakeeper.portal.mk_events_opening")


async def _guests_outside(db: AsyncSession, event_id: int, now: datetime) -> list[int]:
    """The guests who said yes and have not walked into the room already.

    Only a seat tells they have: whoever looks at a room still closed has none
    yet, and is waiting to hear about it.
    """
    rows = (await db.execute(
        select(
            MKEventInvitation.user_id,
            MKEventInvitation.seat_index,
            MKEventInvitation.last_seen_at,
        )
        .join(User, User.id == MKEventInvitation.user_id)
        .where(
            MKEventInvitation.event_id == event_id,
            MKEventInvitation.status == InvitationStatus.ACCEPTED.value,
            ACTIVE_ACCOUNT,
        )
        .order_by(MKEventInvitation.user_id)
    )).all()
    return [
        user_id for user_id, seat, seen in rows
        if seat is None or not is_currently_in_room(seen, now)
    ]


async def announce_open_rooms(db: AsyncSession) -> int:
    """Tell the guests of every event whose room has just opened.

    ``announced_for`` is what keeps the next pass quiet, and what makes a moved
    event news again. An event that started before anybody looked is left alone:
    a reminder of something already running reminds nobody.

    One transaction for each event, its row locked: a cancellation or a new start
    time saved meanwhile is either read here or waits for it to end, and an event
    that cannot be told keeps no other waiting.
    """
    now = datetime.now(timezone.utc)
    to_tell = (
        MKEvent.status == EventStatus.SCHEDULED.value,
        MKEvent.scheduled_at > now,
        MKEvent.scheduled_at <= now + timedelta(minutes=ROOM_OPEN_BEFORE_MIN),
        MKEvent.announced_for.is_distinct_from(MKEvent.scheduled_at),
    )

    async def tell(db: AsyncSession, event_id: int) -> int:
        event = (await db.execute(
            select(MKEvent).where(MKEvent.id == event_id, *to_tell)
            .with_for_update().execution_options(populate_existing=True)
        )).scalar_one_or_none()
        if event is None:
            return 0
        # The start itself, not the minutes left: those are counted when the
        # message is read, which can be long after it was written.
        told = await notifs.create_many(
            db,
            await _guests_outside(db, event.id, now),
            NOTIF_EVENT_ROOM_OPEN,
            {
                "event_id": event.id,
                "title": event.title,
                "scheduled_at": event.scheduled_at.isoformat(),
            },
        )
        event.announced_for = event.scheduled_at
        await db.commit()
        return told

    event_ids = (await db.scalars(select(MKEvent.id).where(*to_tell).order_by(MKEvent.id))).all()
    if not event_ids:
        return 0
    told = sum((await each_in_turn(
        db, [(f"[MKEVENT] room of event {event_id}", partial(tell, event_id=event_id)) for event_id in event_ids],
    )).values())
    logger.info("[MKEVENT] %d guest(s) told over %d open room(s)", told, len(event_ids))
    return told
