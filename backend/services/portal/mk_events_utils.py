"""Shared helpers for the MediaKeeper Events layer: constants, user label
resolver, event serializer, scheduling-conflict check."""
import logging
from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta, timezone

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import assume_utc
from models.portal.event import (
    EventStatus,
    InvitationStatus,
    MKEvent,
    MKEventInvitation,
)
from models.portal.profile import UserProfile
from models.user import User
from services.portal._display_name import public_display_name, staff_badge
from services.portal._rank_tiers import tier_for_level
from services.portal.account_state import is_open
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.avatars import avatar_public_url
from services.settings import get_portal_default_language

logger = logging.getLogger("mediakeeper.portal.mk_events")

MAX_INVITE_RETRIES = 3
# Hard ceiling for per-event capacity. Picks the upper bound of the
# admin-tunable range (``portal.events.max_participants_max``) so the
# legacy seat-allocation tests keep working without an admin row.
# Used as a clamp when ``event.max_participants`` is out of bounds —
# never as a default for the cinema layout.
MAX_PARTICIPANTS = 20
ROOM_OPEN_BEFORE_MIN = 15
# Hard time-based cutoff so an event that nobody marked ``done`` can't
# stay "live" forever: the cinema room closes that many hours past
# ``scheduled_at`` for each title on the bill, so a marathon runs to its end.
ROOM_HOURS_PER_TITLE = 6
MAX_TITLES = 20
LONGEST_EVENT = timedelta(hours=ROOM_HOURS_PER_TITLE * MAX_TITLES)
# Live presence in the cinema room: a viewer is ``online`` when the
# front-end has heart-beat them within this window; past it the seat
# avatar disappears from peers' view though the seat stays reserved
# (``MKEventInvitation.last_seen_at``). Graceful exits (tab/window close,
# navigation, leave button) clear ``last_seen_at`` immediately via
# ``/leave``, so this window only governs ungraceful disconnects. It is
# kept well above the 5 s heartbeat because browsers throttle background-
# tab timers down to ~once a minute: a generous window keeps a
# switched-away tab seated instead of flapping out — only a real close
# removes the avatar promptly.
PRESENCE_WINDOW_SECONDS = 90


def for_everybody() -> ColumnElement[bool]:
    """The events whoever wants can see and join: public ones, whose host is still there. Without them,
    they are left to those already invited."""
    return and_(MKEvent.kind == "public", is_open(MKEvent.creator_user_id))


async def hold_event(db: AsyncSession, event_id: int) -> MKEvent | None:
    """The event as it is now, held until the commit: of two who take its last seat or cancel it at once, the
    second sees what the first did. ``key_share``: an invitation just created holds its event in reading, and two
    answers would otherwise wait for each other."""
    return await db.scalar(
        select(MKEvent).where(MKEvent.id == event_id)
        .with_for_update(key_share=True).execution_options(populate_existing=True)
    )


async def is_for_everybody(db: AsyncSession, event_id: int) -> bool:
    return bool(await db.scalar(select(MKEvent.id).where(MKEvent.id == event_id, for_everybody())))


def _since(moment: datetime, now: datetime | None) -> timedelta:
    """How long ago it was, negative for a moment to come. Both sides take the same rule:
    SQLite strips the offset where PostgreSQL keeps it, and callers may pass a naive ``now``."""
    return assume_utc(now or datetime.now(timezone.utc)) - assume_utc(moment)


def is_currently_in_room(
    last_seen_at: datetime | None, now: datetime | None = None,
) -> bool:
    """True when the viewer has heart-beat within the presence window."""
    if last_seen_at is None:
        return False
    return _since(last_seen_at, now) <= timedelta(seconds=PRESENCE_WINDOW_SECONDS)


def is_event_terminated(event: MKEvent, now: datetime | None = None) -> bool:
    """True when the event no longer accepts room entries or accepts.

    The function is purely time / status driven so it stays cheap to
    evaluate on every list serialisation. Three terminal signals:

    - ``status == "cancelled"`` — explicit creator cancellation.
    - ``status == "done"`` — explicit marker (unset in production today,
      but reserved for the future "everyone left" cleanup job).
    - ``now > scheduled_at + ROOM_HOURS_PER_TITLE`` for each title — soft
      cutoff so stale events drop out of the live UI without housekeeping.
    """
    if event.status in (EventStatus.CANCELLED.value, EventStatus.DONE.value):
        return True
    if not event.scheduled_at:
        return False
    titles = len(event.tmdb_ids or []) or 1
    return _since(event.scheduled_at, now) > timedelta(hours=ROOM_HOURS_PER_TITLE * titles)


def closed_reason(event: MKEvent, now: datetime | None = None) -> str | None:
    """Why the room of this event is closed, None while it is not.

    Told apart because a page acts on it: whoever is seated leaves a cancelled event,
    while the time limit puts nobody out in the middle of a long marathon.
    """
    if event.status == EventStatus.CANCELLED.value:
        return "event_cancelled"
    return "event_ended" if is_event_terminated(event, now) else None


async def _user_label(
    db: AsyncSession, user_id: int | None, lang: str | None = None,
) -> str | None:
    """Resolve a user_id to their public name, as the chat shows it.

    Their pseudo, the generated one while they never confirmed theirs, the
    admin label for an admin: never the sign-in name. ``lang`` defaults to
    the portal language, since notification payloads are stored before
    anyone reads them.

    Returns ``None`` for a purged user (``user_id IS NULL``, FK
    ``SET NULL`` since migration 041) so callers can render a localised
    "Deleted user" placeholder.
    """
    if user_id is None:
        return None
    return (await _user_labels(db, {user_id}, lang or await get_portal_default_language(db)))[user_id]


async def _user_labels(db: AsyncSession, user_ids: Collection[int], lang: str) -> dict[int, str]:
    """The same for several, in one query."""
    names = {row.user_id: row for row in await db.execute(
        select(UserProfile.user_id, UserProfile.display_name, UserProfile.display_name_must_set)
        .where(UserProfile.user_id.in_(user_ids))
    )} if user_ids else {}
    return {
        user_id: public_display_name(row.display_name, row.display_name_must_set, user_id, lang)
        if (row := names.get(user_id)) else public_display_name(None, True, user_id, lang)
        for user_id in user_ids
    }


def room_opens_at(event: MKEvent) -> datetime:
    return assume_utc(event.scheduled_at) - timedelta(minutes=ROOM_OPEN_BEFORE_MIN)


async def is_invitable(db: AsyncSession, user_id: int) -> bool:
    """True iff ``user_id`` may be added as an event guest: an active,
    public, non-admin portal profile.

    Mirrors the invite picker's visibility filter (``search_members``) so a
    private profile or the admin account can never be invited — even via a
    direct API call or a crafted ``invitees`` payload — honouring the
    "private profile = not invitable" contract.
    """
    row = (await db.execute(
        select(
            UserProfile.is_public,
            UserProfile.role,
            UserProfile.account_active,
            UserProfile.deleted_at,
        )
        .join(User, User.id == UserProfile.user_id)
        .where(UserProfile.user_id == user_id, User.is_active.is_(True))
    )).first()
    if row is None:
        return False
    return (
        bool(row.is_public)
        and row.role != ROLE_ADMIN
        and bool(row.account_active)
        and row.deleted_at is None
    )


async def _serialize_event(
    db: AsyncSession, event: MKEvent, lang: str | None = None,
) -> dict:
    """Plain-dict representation including invitations + creator name.

    Guests and creator carry their public name (see ``_user_label``),
    never their sign-in name; ``lang`` is the viewer's, the portal
    language when omitted.
    """
    return (await serialize_events(db, [event], lang))[0]


async def serialize_events(
    db: AsyncSession, events: Sequence[MKEvent], lang: str | None = None,
) -> list[dict]:
    """The same for several, in as many queries as for one."""
    if not events:
        return []
    lang = lang or await get_portal_default_language(db)
    creators = {event.creator_user_id for event in events if event.creator_user_id is not None}
    labels = await _user_labels(db, creators, lang)
    guests = await _guests_of(db, [event.id for event in events], lang)
    return [_as_dict(event, labels.get(event.creator_user_id), guests[event.id]) for event in events]


async def _guests_of(db: AsyncSession, event_ids: Sequence[int], lang: str) -> dict[int, list[dict]]:
    """The invitations of each event, under the public names of the guests."""
    inv_rows = await db.execute(
        select(
            MKEventInvitation,
            UserProfile.display_name,
            UserProfile.display_name_must_set,
            UserProfile.role,
            UserProfile.avatar_url,
            UserProfile.avatar_custom_path,
            UserProfile.level,
        )
        .join(UserProfile, UserProfile.user_id == MKEventInvitation.user_id, isouter=True)
        .where(MKEventInvitation.event_id.in_(event_ids))
        .order_by(MKEventInvitation.id)
    )
    guests = defaultdict(list)
    now = datetime.now(timezone.utc)
    for inv, display, must_set, role, emby_avatar, custom_avatar_path, level in inv_rows:
        # Custom uploads take precedence over the Emby-proxied URL — same
        # rule the profile serializer applies. The seats UI falls back to
        # the name initial when both are missing.
        avatar = avatar_public_url(custom_avatar_path) if custom_avatar_path else emby_avatar
        eff_level = level or 1
        guests[inv.event_id].append({
            "id": inv.id,
            "user_id": inv.user_id,
            "username": public_display_name(display, must_set, inv.user_id, lang),
            "badge": staff_badge(role),
            "avatar_url": avatar,
            "level": eff_level,
            "tier": tier_for_level(eff_level),
            "status": inv.status,
            "invite_count": inv.invite_count,
            "seat_index": inv.seat_index,
            # Per-user marathon step (see migration 051). Drives the
            # launch CTA + the "X/Y" cell in the marathon panel so
            # latecomers can stay on their film while peers advance.
            "user_step": inv.user_step,
            # Live presence flag for the seats UI — the seat row is
            # kept (returning viewer takes back the same seat) but
            # the avatar fades out once the heartbeat lapses.
            "last_seen_at": inv.last_seen_at.isoformat() if inv.last_seen_at else None,
            "is_currently_in_room": is_currently_in_room(inv.last_seen_at, now),
            "responded_at": inv.responded_at.isoformat() if inv.responded_at else None,
        })
    return guests


def _as_dict(event: MKEvent, creator_label: str | None, invitations: list[dict]) -> dict:
    accepted_count = sum(1 for i in invitations if i["status"] == InvitationStatus.ACCEPTED.value)
    max_p = int(event.max_participants or 0)
    return {
        "id": event.id,
        "creator_user_id": event.creator_user_id,
        "creator_label": creator_label,
        # ``True`` once the creator has been GDPR-purged. Lets the UI
        # swap the label for the "Deleted user" placeholder without
        # extra round-trips.
        "creator_deleted": event.creator_user_id is None,
        "title": event.title,
        "kind": event.kind,
        "tmdb_ids": event.tmdb_ids or [],
        "scheduled_at": event.scheduled_at.isoformat() if event.scheduled_at else None,
        "comment": event.comment,
        "status": event.status,
        # Composite flag the front-end uses to gray out the join / accept
        # buttons and surface a "Terminated" pill so users don't dive into
        # a dead cinema room. Mirrors ``is_event_terminated``.
        "is_terminated": is_event_terminated(event),
        "room_opened_at": event.room_opened_at.isoformat() if event.room_opened_at else None,
        "current_step": event.current_step,
        # Per-event capacity surface so the front-end can render the
        # right grid (5/10/15/20 seats) and a "Complet" pill on public
        # event cards once ``accepted_count >= max_participants``.
        "max_participants": max_p,
        "accepted_count": accepted_count,
        "is_full": max_p > 0 and accepted_count >= max_p,
        "invitations": invitations,
        "created_at": event.created_at.isoformat() if event.created_at else None,
        "updated_at": event.updated_at.isoformat() if event.updated_at else None,
    }


def room_refusal(inv: MKEventInvitation | None) -> str | None:
    """Why this invitation does not open the cinema room, None when it does. A guest the
    host removed is told so, not that they never accepted."""
    status = inv.status if inv else None
    if status == InvitationStatus.ACCEPTED.value:
        return None
    return "removed_user" if status == InvitationStatus.REMOVED.value else "not_member"


async def _count_seated(db: AsyncSession, event_id: int) -> int:
    """Return how many accepted invitations currently hold a seat.

    Used by ``enter_room`` to assign the next sequential ``seat_index``
    (0..N-1) so the cinema layout never has gaps — the front-end picks
    a centred grid position from that index.
    """
    return int((await db.execute(
        select(func.count(MKEventInvitation.id)).where(
            MKEventInvitation.event_id == event_id,
            MKEventInvitation.status == InvitationStatus.ACCEPTED.value,
            MKEventInvitation.seat_index.isnot(None),
        )
    )).scalar() or 0)


async def _compact_seats(db: AsyncSession, event_id: int) -> None:
    """Reassign ``seat_index`` 0..N-1 to the seated invitations,
    ordered by ``responded_at``.

    Called after a viewer declines or is removed so the remaining
    avatars compact back to the centre of the cinema layout (option B
    rebalance). The locked rows in the surrounding atomic step keep
    this from racing with a concurrent ``enter_room``.
    """
    rows = (await db.execute(
        select(MKEventInvitation).where(
            MKEventInvitation.event_id == event_id,
            MKEventInvitation.status == InvitationStatus.ACCEPTED.value,
            MKEventInvitation.seat_index.isnot(None),
        ).order_by(MKEventInvitation.responded_at, MKEventInvitation.id)
    )).scalars().all()
    for idx, inv in enumerate(rows):
        if inv.seat_index != idx:
            inv.seat_index = idx
            db.add(inv)


async def _has_conflict(
    db: AsyncSession,
    user_id: int,
    scheduled_at: datetime,
    *,
    exclude_event_id: int | None = None,
) -> bool:
    """
    Approximate overlap check: returns True if the user is already
    accepted on another event whose start time is within ±2h of the
    new one. We don't store durations yet so a fixed window is the
    safest pragmatic approach.

    ``exclude_event_id`` skips a specific row from the count. The
    accept flow uses it to exclude the event being accepted right
    now — the invitation row is flipped to ``accepted`` in the same
    session before the check runs, so the read-your-writes view of
    that session would otherwise treat the event as colliding with
    itself.
    """
    window_start = scheduled_at - timedelta(hours=2)
    window_end = scheduled_at + timedelta(hours=2)
    stmt = (
        select(func.count(MKEvent.id))
        .join(MKEventInvitation, MKEventInvitation.event_id == MKEvent.id)
        .where(
            MKEventInvitation.user_id == user_id,
            MKEventInvitation.status == InvitationStatus.ACCEPTED.value,
            MKEvent.status == EventStatus.SCHEDULED.value,
            MKEvent.scheduled_at >= window_start,
            MKEvent.scheduled_at <= window_end,
        )
    )
    if exclude_event_id is not None:
        stmt = stmt.where(MKEvent.id != exclude_event_id)
    res = await db.execute(stmt)
    return int(res.scalar() or 0) > 0
