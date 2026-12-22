"""What a player did beside watching, read as moments: requests, messages, evenings, lists."""
from collections.abc import Callable, Collection
from datetime import timedelta

from sqlalchemy import Select, String, and_, case, cast, func, null, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.requests import ACCEPTED_REQUEST_STATUSES
from core.datetimes import to_utc
from models.portal.chat import ChatMessage
from models.portal.event import EventStatus, MKEvent, MKEventInvitation
from models.portal.request import MediaRequest
from models.portal.social import UserList, UserListItem
from models.portal.ticket import Ticket
from models.portal.xp_ledger import XpLedger
from services.portal.mk_events_utils import ROOM_OPEN_BEFORE_MIN

from ._lists import SHARED, list_moments
from ._progress import Moments, in_order

REQUESTS = "requests_created"
ACCEPTED_REQUESTS = "requests_approved"
EVENINGS = "events_created"
SHARED_LISTS = "lists_public_created"
FULLEST_LIST = "lists_max_items"
_ROOM_OPENS_BEFORE = timedelta(minutes=ROOM_OPEN_BEFORE_MIN)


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
    return select(MKEvent.scheduled_at, MKEvent.room_opened_at).where(
        MKEvent.creator_user_id == user_id,
        MKEvent.status != EventStatus.CANCELLED.value,
        a_guest_took_a_seat,
    )


# One row per step, holding its moment, or nothing when it is not known for certain. Evenings and
# lists are only counted here, and dated apart.
_STEPS: dict[str, Callable[[int], Select]] = {
    REQUESTS: lambda user_id: select(MediaRequest.created_at).where(MediaRequest.user_id == user_id),
    # Nothing keeps the day a request was accepted, except when it was at once.
    ACCEPTED_REQUESTS: lambda user_id: select(
        case((and_(MediaRequest.auto_approved.is_(True), MediaRequest.retry_count == 0), MediaRequest.created_at)),
    ).where(MediaRequest.user_id == user_id, MediaRequest.status.in_(ACCEPTED_REQUEST_STATUSES)),
    # Erased as they get old: the first one there is not the first one sent.
    "chat_messages": lambda user_id: select(null().label("unknown")).where(ChatMessage.user_id == user_id),
    "tickets_created": lambda user_id: select(Ticket.created_at).where(Ticket.user_id == user_id),
    EVENINGS: _evenings,
    # The openings of the Surprise overlay, which its endpoint records in the ledger.
    "surprise_used": lambda user_id: select(XpLedger.created_at).where(
        XpLedger.user_id == user_id, XpLedger.action == "surprise_used",
    ),
    SHARED_LISTS: lambda user_id: select(UserList.id).where(
        UserList.user_id == user_id, UserList.is_deleted.is_(False), UserList.privacy.in_(SHARED),
    ),
}
COUNTERS = (*_STEPS, FULLEST_LIST)


async def count_counters(db: AsyncSession, user_id: int, keys: Collection[str]) -> dict[str, Moments]:
    """As many undated steps as each counter holds: all a check needs."""
    return {
        key: (None,) * (
            await _fullest_list(db, user_id) if key == FULLEST_LIST
            else await db.scalar(select(func.count()).select_from(_STEPS[key](user_id).subquery())) or 0
        )
        for key in keys
    }


async def date_counters(db: AsyncSession, user_id: int, keys: Collection[str]) -> dict[str, Moments]:
    """One moment per step."""
    moments = {
        key: in_order(to_utc(moment) for moment in (await db.execute(_STEPS[key](user_id))).scalars())
        for key in keys if key not in (EVENINGS, SHARED_LISTS, FULLEST_LIST)
    }
    if EVENINGS in keys:
        moments[EVENINGS] = await _evening_moments(db, user_id)
    if not moments.keys().isdisjoint((REQUESTS, ACCEPTED_REQUESTS)) and await _lost_a_request(db, user_id):
        moments |= {key: [None] * len(moments[key]) for key in (REQUESTS, ACCEPTED_REQUESTS) if key in keys}
    if not {SHARED_LISTS, FULLEST_LIST}.isdisjoint(keys):
        shared, fullest = await list_moments(db, user_id)
        moments |= {key: found for key, found in ((SHARED_LISTS, shared), (FULLEST_LIST, fullest)) if key in keys}
    return moments


async def _evening_moments(db: AsyncSession, user_id: int) -> Moments:
    """The opening of each room. An evening moved after that keeps the guests it had seated:
    nothing says which of its dates they came to."""
    evenings = (await db.execute(_evenings(user_id))).all()
    return in_order(
        to_utc(opened) if opened and to_utc(planned) - to_utc(opened) <= _ROOM_OPENS_BEFORE else None
        for planned, opened in evenings
    )


async def _lost_a_request(db: AsyncSession, user_id: int) -> bool:
    """Whether an admin deleted one for good. It counted in its time, and only its XP still says so."""
    return await db.scalar(
        select(XpLedger.id).where(
            XpLedger.user_id == user_id, XpLedger.action == "request_created",
            XpLedger.reference.not_in(select(cast(MediaRequest.id, String)).where(MediaRequest.user_id == user_id)),
        ).limit(1)
    ) is not None


async def _fullest_list(db: AsyncSession, user_id: int) -> int:
    """The most items one list holds, whatever its privacy: the curation, not the sharing."""
    sizes = (
        select(func.count().label("size")).select_from(UserListItem)
        .join(UserList, UserList.id == UserListItem.list_id)
        .where(UserList.user_id == user_id, UserList.is_deleted.is_(False))
        .group_by(UserListItem.list_id).subquery()
    )
    return await db.scalar(select(func.max(sizes.c.size))) or 0
