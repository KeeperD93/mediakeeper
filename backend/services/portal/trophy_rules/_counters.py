"""What a player did beside watching, read as moments: requests, messages, evenings, lists."""
from collections.abc import Callable, Collection
from datetime import datetime, timedelta

from sqlalchemy import (
    ColumnElement,
    Select,
    String,
    and_,
    case,
    cast,
    func,
    null,
    or_,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession

from constants.requests import ACCEPTED_REQUEST_STATUSES
from constants.xp_actions import POLL_ANSWERED_XP_ACTION
from core.datetimes import to_utc
from models.portal.chat import ChatMessage
from models.portal.event import (
    EventStatus,
    InvitationStatus,
    MKEvent,
    MKEventInvitation,
    MKEventMessage,
)
from models.portal.request import MediaRequest
from models.portal.social import UserList, UserListItem
from models.portal.ticket import Ticket
from models.portal.xp_ledger import XpLedger
from services.portal.gdpr_erased import has_erased_somebody
from services.portal.mk_events_utils import ROOM_OPEN_BEFORE_MIN

from ._lists import SHARED, list_moments
from ._progress import Moments, in_order, known_until

REQUESTS = "requests_created"
ACCEPTED_REQUESTS = "requests_approved"
EVENINGS = "events_created"
SHARED_LISTS = "lists_public_created"
POLLS_ANSWERED = "polls_answered"
FULLEST_LIST = "lists_max_items"
_ROOM_OPENS_BEFORE = timedelta(minutes=ROOM_OPEN_BEFORE_MIN)


def _took_place(user_id: int) -> ColumnElement[bool]:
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
    return and_(MKEvent.status != EventStatus.CANCELLED.value, a_guest_took_a_seat)


# One row per step, holding its moment, or nothing when it is not known for certain. Evenings and
# lists are only counted here, and dated apart.
_STEPS: dict[str, Callable[[int], Select]] = {
    REQUESTS: lambda user_id: select(MediaRequest.created_at).where(MediaRequest.user_id == user_id),
    # Nothing keeps the day a request was accepted, except when it was at once.
    ACCEPTED_REQUESTS: lambda user_id: select(
        case((and_(MediaRequest.auto_approved.is_(True), MediaRequest.retry_count == 0), MediaRequest.created_at)),
    ).where(MediaRequest.user_id == user_id, MediaRequest.status.in_(ACCEPTED_REQUEST_STATUSES)),
    # Erased as they get old: the first one there is not the first one sent.
    "chat_messages": lambda user_id: select(null().label("unknown")).where(
        ChatMessage.user_id == user_id, ChatMessage.deleted.is_(False),
    ),
    "tickets_created": lambda user_id: select(Ticket.created_at).where(Ticket.user_id == user_id),
    EVENINGS: lambda user_id: select(MKEvent.id).where(MKEvent.creator_user_id == user_id, _took_place(user_id)),
    # The openings of the Surprise overlay, which its endpoint records in the ledger.
    "surprise_used": lambda user_id: select(XpLedger.created_at).where(
        XpLedger.user_id == user_id, XpLedger.action == "surprise_used",
    ),
    # What the polls paid, and not the answers: an anonymous poll forgets who gave them, and one that
    # does not ask everyone pays nothing.
    POLLS_ANSWERED: lambda user_id: select(XpLedger.created_at).where(
        XpLedger.user_id == user_id, XpLedger.action == POLL_ANSWERED_XP_ACTION,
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
    moments: dict[str, Moments] = {
        key: in_order(to_utc(moment) for moment in (await db.execute(_STEPS[key](user_id))).scalars())
        for key in keys if key not in (EVENINGS, SHARED_LISTS, FULLEST_LIST)
    }
    if EVENINGS in keys:
        moments[EVENINGS] = await _evening_moments(db, user_id)
    if ACCEPTED_REQUESTS in keys:
        moments[ACCEPTED_REQUESTS] = known_until(moments[ACCEPTED_REQUESTS], await _taken_back_since(db, user_id))
    if not moments.keys().isdisjoint((REQUESTS, ACCEPTED_REQUESTS)) and await _lost_a_request(db, user_id):
        moments |= {key: [None] * len(moments[key]) for key in (REQUESTS, ACCEPTED_REQUESTS) if key in keys}
    if not {SHARED_LISTS, FULLEST_LIST}.isdisjoint(keys):
        shared, fullest = await list_moments(db, user_id)
        moments |= {key: found for key, found in ((SHARED_LISTS, shared), (FULLEST_LIST, fullest)) if key in keys}
    return moments


async def _evening_moments(db: AsyncSession, user_id: int) -> Moments:
    """The opening of each room. An evening moved after that keeps the guests it had seated:
    nothing says which of its dates they came to. A room that opened and does not count may have:
    a guest declines afterwards or erases their account, the host cancels an evening long gone."""
    counts = _took_place(user_id)
    evenings = [(to_utc(planned), to_utc(opened), counted) for planned, opened, counted in (await db.execute(
        select(MKEvent.scheduled_at, MKEvent.room_opened_at, counts)
        .where(MKEvent.creator_user_id == user_id, or_(MKEvent.room_opened_at.is_not(None), counts))
    )).all()]
    moments = in_order(
        opened if planned and opened and planned - opened <= _ROOM_OPENS_BEFORE else None
        for planned, opened, counted in evenings if counted
    )
    return known_until(moments, min((opened for _, opened, counted in evenings if opened and not counted), default=None))


async def load_evenings_in_doubt(db: AsyncSession, user_id: int) -> int:
    """How many rooms opened without a guest to be seen today, that one may have come to: they said no since,
    the host put them out, on a day nothing tells, or all that is left is a message of theirs. An account erased
    takes its invitations along: once one was, any of these rooms may be where they sat."""
    by_somebody_else = select(MKEventMessage.id).where(
        MKEventMessage.event_id == MKEvent.id, MKEventMessage.user_id.is_distinct_from(user_id),
    ).exists()
    left_since = select(MKEventInvitation.id).where(
        MKEventInvitation.event_id == MKEvent.id, MKEventInvitation.user_id != user_id, or_(
            MKEventInvitation.status == InvitationStatus.REMOVED.value,
            and_(MKEventInvitation.status == InvitationStatus.DECLINED.value, MKEventInvitation.responded_at > MKEvent.room_opened_at),
        ),
    ).exists()
    traces = [] if await has_erased_somebody(db) else [or_(by_somebody_else, left_since)]
    return await db.scalar(select(func.count()).select_from(MKEvent).where(
        MKEvent.creator_user_id == user_id, MKEvent.status != EventStatus.CANCELLED.value, MKEvent.room_opened_at.is_not(None),
        ~_took_place(user_id), *traces,
    )) or 0


async def _taken_back_since(db: AsyncSession, user_id: int) -> datetime | None:
    """When the first of the requests refused after they had been accepted was made. One asked for
    again may have been accepted before, too: only its last answer is kept."""
    return to_utc(await db.scalar(select(func.min(MediaRequest.created_at)).where(
        MediaRequest.user_id == user_id, MediaRequest.status.not_in(ACCEPTED_REQUEST_STATUSES),
        or_(
            MediaRequest.auto_approved.is_(True), MediaRequest.approved_by.is_not(None),
            MediaRequest.available_at.is_not(None), MediaRequest.retry_count > 0,
        ),
    )))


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
