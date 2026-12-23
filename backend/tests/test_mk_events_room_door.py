"""The door of the cinema room, by the answers a page really gets.

The page reads the refusal's code to tell a removed guest from a room not open yet: a
code that changes, or comes in another shape, leaves it blank.
"""
from datetime import UTC, datetime, timedelta

import pytest

from models.portal.event import EventStatus, InvitationStatus, MKEvent, MKEventInvitation
from services.portal.mk_events_utils import ROOM_HOURS_PER_TITLE, ROOM_OPEN_BEFORE_MIN
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

OPEN = timedelta(minutes=ROOM_OPEN_BEFORE_MIN - 10)
EARLY = timedelta(days=1)
OVER = -timedelta(hours=ROOM_HOURS_PER_TITLE + 1)

ACCEPTED = InvitationStatus.ACCEPTED.value
REMOVED = InvitationStatus.REMOVED.value


async def _guest_at_the_door(
    client, db, *, starts_in: timedelta, status: str | None, kind="private", titles: int = 1,
):
    """An event and its guest, signed in; no invitation at all when ``status`` is None."""
    host, _ = await make_portal_user(db, username="alice")
    guest, _ = await make_portal_user(db, username="bob")
    event = MKEvent(
        creator_user_id=host.id,
        title="Movie Night",
        kind=kind,
        tmdb_ids=[
            {"tmdb_id": 12345 + n, "media_type": "movie", "title": f"Test Movie {n}"} for n in range(titles)
        ],
        scheduled_at=datetime.now(UTC) + starts_in,
        status=EventStatus.SCHEDULED.value,
        max_participants=5,
    )
    db.add(event)
    await db.flush()
    invitation = None
    if status:
        invitation = MKEventInvitation(
            event_id=event.id, user_id=guest.id, status=status, invite_count=1,
        )
        db.add(invitation)
    await db.commit()
    client.cookies.set(PORTAL_COOKIE, portal_token(guest.username))
    return event, invitation


@pytest.mark.parametrize(("starts_in", "status", "kind", "refusal"), [
    (OPEN, REMOVED, "private", (403, "removed_user")),
    (OPEN, REMOVED, "public", (403, "removed_user")),
    (EARLY, REMOVED, "private", (403, "removed_user")),  # told now, not when the doors open
    (OPEN, InvitationStatus.DECLINED.value, "private", (403, "not_member")),
    (OPEN, InvitationStatus.PENDING.value, "private", (403, "not_member")),
    (EARLY, None, "public", (403, "not_member")),
    (EARLY, ACCEPTED, "private", (400, "room_not_open")),
    (OVER, ACCEPTED, "private", (400, "event_ended")),
    (OVER, REMOVED, "private", (400, "event_ended")),
])
async def test_the_door_says_why_it_stays_shut(
    client, db_session, starts_in, status, kind, refusal,
):
    event, _ = await _guest_at_the_door(
        client, db_session, starts_in=starts_in, status=status, kind=kind,
    )

    r = await client.post(f"/api/portal/events/rooms/{event.id}/enter")

    assert (r.status_code, r.json()["detail"]) == refusal


async def test_an_event_that_is_gone_says_so(client, db_session):
    await _guest_at_the_door(client, db_session, starts_in=OPEN, status=ACCEPTED)

    r = await client.post("/api/portal/events/rooms/999999/enter")

    assert (r.status_code, r.json()["detail"]) == (404, "not_found")


@pytest.mark.parametrize(("status", "kind", "listed"), [
    (ACCEPTED, "private", True),
    (InvitationStatus.DECLINED.value, "private", True),
    (REMOVED, "private", False),
    (REMOVED, "public", True),
])
async def test_a_private_event_leaves_the_calendar_of_a_removed_guest(
    client, db_session, status, kind, listed,
):
    event, _ = await _guest_at_the_door(
        client, db_session, starts_in=EARLY, status=status, kind=kind,
    )

    items = (await client.get("/api/portal/events/rooms")).json()["items"]
    one = await client.get(f"/api/portal/events/rooms/{event.id}")

    assert [item["id"] for item in items] == ([event.id] if listed else [])
    assert one.status_code == (200 if listed else 403)


async def test_nobody_is_present_before_they_are_seated(client, db_session):
    event, invitation = await _guest_at_the_door(
        client, db_session, starts_in=EARLY, status=ACCEPTED,
    )

    r = await client.post(f"/api/portal/events/rooms/{event.id}/heartbeat")

    assert (r.status_code, r.json()["detail"]) == (409, "not_seated")
    await db_session.refresh(invitation)
    assert invitation.last_seen_at is None


@pytest.mark.parametrize(("change", "refusal"), [
    ({"status": EventStatus.CANCELLED.value}, "event_cancelled"),
    # The page keeps its marathon going on this one: it is no cancellation.
    ({"scheduled_at": datetime.now(UTC) + OVER}, "event_ended"),
])
async def test_a_seated_guest_is_told_a_cancelled_event_from_one_out_of_time(
    client, db_session, change, refusal,
):
    event, _ = await _guest_at_the_door(client, db_session, starts_in=OPEN, status=ACCEPTED)
    room = f"/api/portal/events/rooms/{event.id}"
    assert (await client.post(f"{room}/enter")).status_code == 200

    for field, value in change.items():
        setattr(event, field, value)
    await db_session.commit()
    beat = await client.post(f"{room}/heartbeat")
    back = await client.post(f"{room}/enter")

    assert (beat.status_code, beat.json()["detail"]) == (410, refusal)
    assert (back.status_code, back.json()["detail"]) == (400, refusal)


async def test_a_guest_removed_from_their_seat_is_told_by_the_next_heartbeat(client, db_session):
    event, invitation = await _guest_at_the_door(
        client, db_session, starts_in=OPEN, status=ACCEPTED,
    )
    entered = await client.post(f"/api/portal/events/rooms/{event.id}/enter")
    assert entered.status_code == 200, entered.text
    beat = f"/api/portal/events/rooms/{event.id}/heartbeat"
    assert (await client.post(beat)).status_code == 200

    await db_session.refresh(invitation)
    invitation.status = REMOVED
    invitation.seat_index = None
    await db_session.commit()
    r = await client.post(beat)

    assert (r.status_code, r.json()["detail"]) == (403, "removed_user")


async def test_a_marathon_goes_on_six_hours_per_title(client, db_session):
    """Past the time of a single movie, whoever is seated stays seen, moves on to the next
    title and finds their seat again after a reload; one who is late still comes in."""
    event, invitation = await _guest_at_the_door(
        client, db_session, starts_in=OPEN, status=ACCEPTED, titles=3,
    )
    room = f"/api/portal/events/rooms/{event.id}"
    assert (await client.post(f"{room}/enter")).status_code == 200
    late, _ = await make_portal_user(db_session, username="carol")
    db_session.add(MKEventInvitation(
        event_id=event.id, user_id=late.id, status=InvitationStatus.PENDING.value, invite_count=1,
    ))
    event.scheduled_at = datetime.now(UTC) - timedelta(hours=3 * ROOM_HOURS_PER_TITLE - 1)
    await db_session.commit()

    assert (await client.post(f"{room}/heartbeat")).status_code == 200
    moved = await client.post(f"{room}/advance-self")
    assert (moved.status_code, moved.json().get("user_step")) == (200, 1)
    back = await client.post(f"{room}/enter")
    assert (back.status_code, back.json()["event"]["is_terminated"]) == (200, False)

    client.cookies.set(PORTAL_COOKIE, portal_token(late.username))
    joined = await client.post(f"{room}/respond", json={"decision": "accept"})
    assert joined.status_code == 200, joined.text
    assert (await client.post(f"{room}/enter")).status_code == 200


async def test_a_marathon_ends_too(client, db_session):
    """A page forgotten in a tab does not keep its reader in the room for ever."""
    event, _ = await _guest_at_the_door(
        client, db_session, starts_in=OPEN, status=ACCEPTED, titles=3,
    )
    room = f"/api/portal/events/rooms/{event.id}"
    assert (await client.post(f"{room}/enter")).status_code == 200
    event.scheduled_at = datetime.now(UTC) - timedelta(hours=3 * ROOM_HOURS_PER_TITLE + 1)
    await db_session.commit()

    beat = await client.post(f"{room}/heartbeat")
    assert (beat.status_code, beat.json()["detail"]) == (410, "event_ended")
    assert (await client.get(room)).json()["is_terminated"] is True
