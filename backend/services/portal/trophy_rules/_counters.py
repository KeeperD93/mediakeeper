"""What a player did beside watching, read as moments: requests, messages, evenings, lists."""
from collections.abc import Callable

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.requests import ACCEPTED_REQUEST_STATUSES
from core.datetimes import to_utc
from models.portal.chat import ChatMessage
from models.portal.event import EventStatus, MKEvent, MKEventInvitation
from models.portal.request import MediaRequest
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    PRIVACY_PUBLIC_READONLY,
    UserList,
    UserListItem,
)
from models.portal.ticket import Ticket
from models.portal.xp_ledger import XpLedger

from ._progress import Moments, in_order

FULLEST_LIST = "lists_max_items"


def _evenings(user_id: int) -> Select:
    """Only the evenings that happened: a cancelled one never counts, and at least one member
    other than the host must have taken a seat in the room. A seat outlives the heartbeat, so
    it is the durable trace of someone having come, where ``last_seen_at`` lapses as soon as
    the tab closes."""
    a_guest_took_a_seat = (
        select(MKEventInvitation.id)
        .where(
            MKEventInvitation.event_id == MKEvent.id,
            MKEventInvitation.user_id != user_id,
            MKEventInvitation.seat_index.isnot(None),
        )
        .exists()
    )
    return select(MKEvent.scheduled_at).where(
        MKEvent.creator_user_id == user_id,
        MKEvent.status != EventStatus.CANCELLED.value,
        a_guest_took_a_seat,
    )


# One row per step, holding its moment. A request counts from the day it was made, accepted or
# not: nothing keeps the day it was accepted.
_STEPS: dict[str, Callable[[int], Select]] = {
    "requests_created": lambda user_id: select(MediaRequest.created_at).where(MediaRequest.user_id == user_id),
    "requests_approved": lambda user_id: select(MediaRequest.created_at).where(
        MediaRequest.user_id == user_id, MediaRequest.status.in_(ACCEPTED_REQUEST_STATUSES),
    ),
    "chat_messages": lambda user_id: select(ChatMessage.created_at).where(ChatMessage.user_id == user_id),
    "tickets_created": lambda user_id: select(Ticket.created_at).where(Ticket.user_id == user_id),
    "events_created": _evenings,
    # The openings of the Surprise overlay, which its endpoint records in the ledger.
    "surprise_used": lambda user_id: select(XpLedger.created_at).where(
        XpLedger.user_id == user_id, XpLedger.action == "surprise_used",
    ),
    "lists_public_created": lambda user_id: select(UserList.created_at).where(
        UserList.user_id == user_id,
        UserList.is_deleted.is_(False),
        UserList.privacy.in_((PRIVACY_PUBLIC_READONLY, PRIVACY_COLLABORATIVE)),
    ),
}
COUNTERS = (*_STEPS, FULLEST_LIST)


async def load_counter(db: AsyncSession, key: str, user_id: int, *, dated: bool) -> Moments:
    """One moment per step. Without ``dated`` they are only counted, which is all a check needs."""
    if key == FULLEST_LIST:
        return await _fullest_list(db, user_id, dated=dated)
    steps = _STEPS[key](user_id)
    if dated:
        return in_order(to_utc(moment) for moment in (await db.execute(steps)).scalars())
    return (None,) * (await db.scalar(select(func.count()).select_from(steps.subquery())) or 0)


async def _fullest_list(db: AsyncSession, user_id: int, *, dated: bool) -> Moments:
    """The most items one list holds, whatever its privacy: the curation, not the sharing."""
    items = (
        select(UserListItem.list_id, UserListItem.added_at)
        .join(UserList, UserList.id == UserListItem.list_id)
        .where(UserList.user_id == user_id, UserList.is_deleted.is_(False))
    )
    if not dated:
        held = items.subquery()
        sizes = select(func.count().label("size")).select_from(held).group_by(held.c.list_id).subquery()
        return (None,) * (await db.scalar(select(func.max(sizes.c.size))) or 0)
    sizes_so_far: dict[int, int] = {}
    fullest = []
    for list_id, added_at in (await db.execute(items.order_by(UserListItem.added_at, UserListItem.id))).all():
        sizes_so_far[list_id] = sizes_so_far.get(list_id, 0) + 1
        if sizes_so_far[list_id] > len(fullest):
            fullest.append(to_utc(added_at))
    return fullest
