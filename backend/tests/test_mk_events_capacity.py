"""Accepting an invitation respects the event's capacity.

The accept path used to flip the invitation without ever reading
``max_participants``: the only guard was the greyed-out button in the browser,
so a stale screen, two peers answering at once or a direct call all got in. The
extra member was then counted in "X / Y" and refused at the room door, which is
bounded for good. These tests pin the seat count as the server now holds it.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from core.security import hash_password
from models.portal.event import (
    EventStatus,
    InvitationStatus,
    MKEvent,
    MKEventInvitation,
)
from models.portal.profile import UserProfile
from models.user import User
from services.portal.mk_events_members import respond

pytestmark = pytest.mark.asyncio


async def _member(db, username: str) -> int:
    """Returns the id, never the row: a refused accept rolls the session back, and
    reading a loaded object afterwards raises."""
    user = User(
        username=username,
        hashed_password=hash_password("MemberPassword123!"),
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    db.add(UserProfile(
        user_id=user.id, display_name=username.title(), role="viewer", account_active=True,
    ))
    await db.commit()
    return user.id


async def _event(db, *, host_id: int, seats: int) -> MKEvent:
    event = MKEvent(
        creator_user_id=host_id,
        title="Test Movie night",
        kind="public",
        tmdb_ids=[{"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie"}],
        scheduled_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        status=EventStatus.SCHEDULED.value,
        max_participants=seats,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event


async def _fill(db, event: MKEvent, count: int) -> None:
    """Seat ``count`` members by hand, as earlier accepts would have."""
    for i in range(count):
        guest_id = await _member(db, f"guest{i}")
        db.add(MKEventInvitation(
            event_id=event.id,
            user_id=guest_id,
            status=InvitationStatus.ACCEPTED.value,
            invite_count=1,
        ))
    await db.commit()


async def _accepted_count(db, event_id: int) -> int:
    """Seats taken, counted the way the listing's "X / Y" and ``is_full`` count them.

    Takes the id, never the row: a refused accept rolls the session back, which
    expires every loaded object, and reading one afterwards raises.
    """
    await db.commit()
    return int((await db.execute(
        select(func.count(MKEventInvitation.id)).where(
            MKEventInvitation.event_id == event_id,
            MKEventInvitation.status == InvitationStatus.ACCEPTED.value,
        )
    )).scalar_one())


async def test_an_accept_is_refused_once_the_seats_are_taken(db_session):
    host = await _member(db_session, "alice")
    event = await _event(db_session, host_id=host, seats=2)
    event_id = event.id
    await _fill(db_session, event, 2)
    latecomer = await _member(db_session, "bob")

    result = await respond(db_session, event_id, latecomer, "accept")

    assert result == {"error": "event_full"}
    assert await _accepted_count(db_session, event_id) == 2


async def test_the_last_free_seat_is_still_taken(db_session):
    host = await _member(db_session, "alice")
    event = await _event(db_session, host_id=host, seats=2)
    event_id = event.id
    await _fill(db_session, event, 1)
    guest = await _member(db_session, "bob")

    result = await respond(db_session, event_id, guest, "accept")

    assert result["ok"] is True
    assert await _accepted_count(db_session, event_id) == 2


async def test_two_answers_at_once_cannot_both_take_the_last_seat(db_session):
    host = await _member(db_session, "alice")
    event = await _event(db_session, host_id=host, seats=2)
    event_id = event.id
    await _fill(db_session, event, 1)
    first = await _member(db_session, "bob")
    second = await _member(db_session, "carol")

    results = [
        await respond(db_session, event_id, first, "accept"),
        await respond(db_session, event_id, second, "accept"),
    ]

    assert [bool(r.get("ok")) for r in results] == [True, False]
    assert results[1] == {"error": "event_full"}
    assert await _accepted_count(db_session, event_id) == 2


async def test_declining_frees_the_seat_for_the_next_one(db_session):
    host = await _member(db_session, "alice")
    event = await _event(db_session, host_id=host, seats=1)
    event_id = event.id
    guest = await _member(db_session, "bob")
    latecomer = await _member(db_session, "carol")
    assert (await respond(db_session, event_id, guest, "accept"))["ok"] is True
    assert await respond(db_session, event_id, latecomer, "accept") == {
        "error": "event_full",
    }

    assert (await respond(db_session, event_id, guest, "decline"))["ok"] is True

    assert (await respond(db_session, event_id, latecomer, "accept"))["ok"] is True
    assert await _accepted_count(db_session, event_id) == 1


async def test_an_event_without_a_capacity_accepts_everyone(db_session):
    # ``max_participants`` of 0 is a legacy row: the listing reads it as "no cap",
    # and the accept path must read it the same way.
    host = await _member(db_session, "alice")
    event = await _event(db_session, host_id=host, seats=0)
    event_id = event.id
    await _fill(db_session, event, 3)
    guest = await _member(db_session, "bob")

    assert (await respond(db_session, event_id, guest, "accept"))["ok"] is True
    assert await _accepted_count(db_session, event_id) == 4
