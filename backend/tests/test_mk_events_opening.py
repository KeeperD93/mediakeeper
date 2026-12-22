"""The guests of an event are told when its cinema room opens.

One message stands for both the opening and the reminder, the room opening a
quarter of an hour before the start. These tests pin who hears it, when, and
that nobody hears it twice for the same start.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from constants.notifications import NOTIF_EVENT_ROOM_OPEN
from models.portal.event import (
    EventStatus,
    InvitationStatus,
    MKEvent,
    MKEventInvitation,
    MKNotification,
)
from models.portal.notification_settings import UserNotificationSettings
from services.portal import mk_events
from services.portal.mk_events import (
    ROOM_OPEN_BEFORE_MIN,
    announce_open_rooms,
    update_event,
)
from services.scheduler import Scheduler
from services.scheduler._handlers import _handler_event_room_opening
from services.scheduler._tasks import TASK_DEFINITIONS

ACCEPTED = InvitationStatus.ACCEPTED.value


def _in(minutes: float) -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


async def _event(
    db, host_id: int, *, starts_in: float = 14.5, status: str = EventStatus.SCHEDULED.value,
) -> MKEvent:
    """An event with its host as its first guest, as ``create_event`` leaves it."""
    event = MKEvent(
        creator_user_id=host_id,
        title="Test Movie night",
        kind="private",
        tmdb_ids=[{"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie"}],
        scheduled_at=_in(starts_in),
        status=status,
        max_participants=10,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    await _invite(db, event, host_id)
    return event


async def _invite(
    db, event: MKEvent, user_id: int, *, status: str = ACCEPTED,
    last_seen_at: datetime | None = None,
) -> None:
    db.add(MKEventInvitation(
        event_id=event.id, user_id=user_id, status=status, last_seen_at=last_seen_at,
    ))
    await db.commit()


async def _told(db) -> list[MKNotification]:
    return list((await db.execute(
        select(MKNotification)
        .where(MKNotification.type == NOTIF_EVENT_ROOM_OPEN)
        .order_by(MKNotification.id)
    )).scalars().all())


@pytest.mark.asyncio
async def test_the_guests_who_said_yes_are_told_the_host_included(db_session, make_user):
    host = await make_user("alice")
    guest = await make_user("bob")
    event = await _event(db_session, host.id)
    await _invite(db_session, event, guest.id)
    for name, status in (
        ("carol", InvitationStatus.PENDING),
        ("dave", InvitationStatus.DECLINED),
        ("erin", InvitationStatus.REMOVED),
    ):
        await _invite(db_session, event, (await make_user(name)).id, status=status.value)

    assert await announce_open_rooms(db_session) == 2

    rows = await _told(db_session)
    assert [n.user_id for n in rows] == [host.id, guest.id]
    assert rows[0].payload == {
        "event_id": event.id, "title": "Test Movie night", "minutes": 15,
    }


@pytest.mark.asyncio
async def test_the_next_pass_says_nothing_more(db_session, make_user):
    host = await make_user("alice")
    await _event(db_session, host.id)

    assert await announce_open_rooms(db_session) == 1
    # The pass saved its own work: nothing left for a later rollback to undo.
    await db_session.rollback()

    assert await announce_open_rooms(db_session) == 0
    assert len(await _told(db_session)) == 1


@pytest.mark.asyncio
async def test_two_rooms_opening_together_each_tell_their_own_guests(db_session, make_user):
    alice, bob = await make_user("alice"), await make_user("bob")
    first = await _event(db_session, alice.id)
    second = await _event(db_session, bob.id)

    assert await announce_open_rooms(db_session) == 2

    assert [(n.user_id, n.payload["event_id"]) for n in await _told(db_session)] == [
        (alice.id, first.id), (bob.id, second.id),
    ]


@pytest.mark.asyncio
async def test_an_event_moved_to_another_hour_is_announced_again(db_session, make_user):
    host = await make_user("alice")
    event = await _event(db_session, host.id)
    await announce_open_rooms(db_session)

    await update_event(db_session, event.id, host.id, scheduled_at=_in(9.5))

    assert await announce_open_rooms(db_session) == 1
    assert [n.payload["minutes"] for n in await _told(db_session)] == [15, 10]


@pytest.mark.asyncio
async def test_an_event_edited_without_moving_stays_quiet(db_session, make_user):
    host = await make_user("alice")
    event = await _event(db_session, host.id)
    await announce_open_rooms(db_session)

    await update_event(db_session, event.id, host.id, title="Another title")

    assert await announce_open_rooms(db_session) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("starts_in", "status"),
    [
        (ROOM_OPEN_BEFORE_MIN + 1, EventStatus.SCHEDULED.value),
        (-1, EventStatus.SCHEDULED.value),
        (10, EventStatus.CANCELLED.value),
        (10, EventStatus.DONE.value),
    ],
    ids=["room still closed", "already started", "cancelled", "done"],
)
async def test_a_room_that_is_not_opening_is_not_announced(
    db_session, make_user, starts_in, status,
):
    host = await make_user("alice")
    await _event(db_session, host.id, starts_in=starts_in, status=status)

    assert await announce_open_rooms(db_session) == 0
    assert await _told(db_session) == []


@pytest.mark.asyncio
async def test_a_late_pass_says_the_minutes_really_left(db_session, make_user):
    host = await make_user("alice")
    await _event(db_session, host.id, starts_in=3.5)

    await announce_open_rooms(db_session)

    assert (await _told(db_session))[0].payload["minutes"] == 4


@pytest.mark.asyncio
async def test_whoever_is_already_in_the_room_is_left_in_peace(db_session, make_user):
    host = await make_user("alice")
    seated = await make_user("bob")
    gone = await make_user("carol")
    event = await _event(db_session, host.id)
    await _invite(db_session, event, seated.id, last_seen_at=_in(0))
    # Walked in, then closed the tab: worth telling again.
    await _invite(db_session, event, gone.id, last_seen_at=_in(-5))

    await announce_open_rooms(db_session)

    assert [n.user_id for n in await _told(db_session)] == [host.id, gone.id]


@pytest.mark.asyncio
async def test_a_closed_account_is_told_nothing(db_session, make_user):
    host = await make_user("alice")
    closed = await make_user("bob")
    event = await _event(db_session, host.id)
    await _invite(db_session, event, closed.id)
    closed.is_active = False
    await db_session.commit()

    await announce_open_rooms(db_session)

    assert [n.user_id for n in await _told(db_session)] == [host.id]


@pytest.mark.asyncio
async def test_a_guest_who_turned_the_line_off_is_told_nothing(db_session, make_user):
    host = await make_user("alice")
    db_session.add(UserNotificationSettings(
        user_id=host.id, situations={NOTIF_EVENT_ROOM_OPEN: False},
    ))
    event = await _event(db_session, host.id)

    assert await announce_open_rooms(db_session) == 0

    assert await _told(db_session) == []
    # Announced all the same: turning the line back on does not wake it up.
    await db_session.refresh(event)
    assert event.announced_for == event.scheduled_at


@pytest.mark.asyncio
async def test_the_scheduled_task_runs_every_minute_and_never_queues(monkeypatch):
    defn = TASK_DEFINITIONS["event_room_opening"]
    assert defn["default_on"] is True
    assert defn["default_sec"] == 60
    assert defn["handler"] is _handler_event_room_opening
    # Held behind a long library scan, the reminder would come after the start.
    assert "event_room_opening" in Scheduler._LIGHTWEIGHT_TASKS

    async def fake_pass(_db):
        return 3

    monkeypatch.setattr(mk_events, "announce_open_rooms", fake_pass)
    assert await _handler_event_room_opening(None) == {"told": 3}
