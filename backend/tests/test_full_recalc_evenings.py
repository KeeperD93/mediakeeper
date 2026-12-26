"""The evenings of a host whose guests are not to be seen any more: Organizer stays when one may have come."""
import pytest
from sqlalchemy import delete, select

from constants.full_recalc import KeptBecause, TakenBecause
from models.portal.event import MKEvent, MKEventInvitation, MKEventMessage
from services.portal.admin_users_emby import create_local_user
from services.portal.full_recalc import Taken
from services.portal.mk_events_crud import cancel_event
from services.portal.mk_events_members import remove_member, respond
from tests._full_recalc_helpers import (
    DAY,
    HOUR,
    MINUTE,
    WON,
    erase_account,
    hold,
    plan_of,
    said_of,
    two_players,
)
from tests._portal_profile_helpers import make_portal_user


@pytest.fixture
async def players(db_session) -> dict[str, int]:
    return await two_players(db_session)


async def _evening(db, host: int, n: int = 1, *, guest: dict | None = None, message_of: tuple[int | None, ...] = (), **fields) -> int:
    """A room opened ``n`` days before the trophy."""
    opened = WON - n * DAY
    event = MKEvent(**{
        "creator_user_id": host, "title": "Test Night", "tmdb_ids": [], "scheduled_at": opened + 10 * MINUTE, "status": "scheduled",
        "room_opened_at": opened, "kind": "private", **fields,
    })
    db.add(event)
    await db.flush()
    db.add_all(MKEventMessage(event_id=event.id, user_id=author, content="Hello") for author in message_of)
    if guest:
        db.add(MKEventInvitation(**{"event_id": event.id, "status": "accepted", "responded_at": opened - HOUR, **guest}))
    await db.commit()
    return event.id


async def _organizer(db, host: int):
    return said_of(await plan_of(db, host), "organizer_1")


@pytest.mark.parametrize("what", [remove_member, respond, None], ids=["put out", "says no", "no seat is left"])
async def test_a_guest_who_came_and_left_since_keeps_the_trophy(db_session, players, what):
    alice, bob = players["alice"], players["bob"]
    evening = await _evening(db_session, alice, guest={"user_id": bob, "seat_index": 1}, message_of=(bob,) if what is None else ())
    await hold(db_session, alice, "organizer_1", WON)
    assert await _organizer(db_session, alice) is None

    if what is remove_member:
        assert "ok" in await remove_member(db_session, evening, alice, bob)
    elif what is respond:
        assert "error" not in await respond(db_session, evening, bob, "decline")
    else:
        await db_session.execute(delete(MKEventInvitation))
        await db_session.commit()

    assert (await _organizer(db_session, alice)).reason is KeptBecause.MAY_HAVE_COUNTED


async def test_a_guest_who_erased_their_account_leaves_a_message(db_session, players):
    alice = players["alice"]
    await hold(db_session, alice, "organizer_1", WON)
    await hold(db_session, alice, "organizer_2", WON)
    for n in range(4):
        await _evening(db_session, alice, n, message_of=(None,))
    plan = await plan_of(db_session, alice)
    assert (said_of(plan, "organizer_1").reason, said_of(plan, "organizer_2").reason) == (KeptBecause.MAY_HAVE_COUNTED, TakenBecause.EVENINGS)
    await _evening(db_session, alice, 4, message_of=(None,))
    assert said_of(await plan_of(db_session, alice), "organizer_2").reason is KeptBecause.MAY_HAVE_COUNTED


@pytest.mark.parametrize("who", ["a member", "a local account"])
async def test_a_guest_who_erased_their_account_may_leave_nothing(db_session, players, monkeypatch, who):
    """Their invitation goes with them, and they had written nothing in the room."""
    alice, guest = players["alice"], players["bob"]
    dana = (await make_portal_user(db_session, username="dana"))[0].id
    if who == "a local account":
        monkeypatch.setenv("MK_ADMIN_USERS", "admin,carol")
        guest = (await create_local_user(db_session, username="carol", password="Test-Password-1", admin_user_id=alice))["user_id"]
    evening = await _evening(db_session, alice, guest={"user_id": guest, "seat_index": 1})
    called_off = await _evening(db_session, alice, 2, guest={"user_id": guest, "seat_index": 1})
    assert "ok" in await cancel_event(db_session, called_off, alice)
    await hold(db_session, alice, "organizer_1", WON)
    await hold(db_session, alice, "organizer_2", WON)
    assert await _organizer(db_session, alice) is None

    await erase_account(db_session, guest)

    assert await db_session.scalar(select(MKEventInvitation.id).where(MKEventInvitation.event_id == evening)) is None
    assert (await _organizer(db_session, alice)).reason is KeptBecause.MAY_HAVE_COUNTED
    # With three whose guest is to be seen, and that count once, it makes four of the five the second asks for.
    for n in range(3, 6):
        await _evening(db_session, alice, n, guest={"user_id": dana, "seat_index": 1})
    assert said_of(await plan_of(db_session, alice), "organizer_2").reason is TakenBecause.EVENINGS
    await _evening(db_session, alice, 6)
    assert said_of(await plan_of(db_session, alice), "organizer_2").reason is KeptBecause.MAY_HAVE_COUNTED


async def test_a_room_nobody_came_to_keeps_nothing(db_session, players):
    """The host alone, who wrote there; a guest who had said no before it opened; a room that never did; an evening called off."""
    alice, bob = players["alice"], players["bob"]
    await hold(db_session, alice, "organizer_1", WON)
    await _evening(db_session, alice, message_of=(alice,))
    await _evening(db_session, alice, guest={"user_id": bob, "status": "declined"})
    await _evening(db_session, alice, guest={"user_id": bob, "status": "removed"}, room_opened_at=None)
    called_off = await _evening(db_session, alice, guest={"user_id": bob, "seat_index": 1}, message_of=(None,))
    assert "ok" in await cancel_event(db_session, called_off, alice)
    assert await _organizer(db_session, alice) == Taken("organizer_1", 0, 1, TakenBecause.EVENINGS, 20)
