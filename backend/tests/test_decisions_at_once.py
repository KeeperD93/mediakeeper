"""Two decisions at the same moment, or one from a page left open: one counts, and nobody is told two things.

In-memory SQLite has one connection for everyone: the races are tried on PostgreSQL.
"""
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from constants.notifications import (
    NOTIF_EVENT_ACCEPTED,
    NOTIF_EVENT_CANCELLED,
    NOTIF_EVENT_DECLINED,
    NOTIF_REQUEST_APPROVED,
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_REQUEST_REJECTED,
    NOTIF_TICKET_RESOLVED,
)
from models.portal.event import (
    EventStatus,
    InvitationStatus,
    MKEvent,
    MKEventInvitation,
    MKNotification,
)
from models.portal.request import MediaRequest
from models.portal.ticket import Ticket
from services.portal.mk_events_crud import cancel_event
from services.portal.mk_events_members import respond
from services.portal.requests_status import delete_request, update_request_status
from services.portal.tickets import update_ticket_status
from tests._at_once import at_once
from tests._portal_profile_helpers import (
    PORTAL_COOKIE,
    make_portal_user,
    portal_token,
)
from tests._postgres_database import needs_postgres

DONE = {"success": True}


async def _told(db) -> Counter:
    return Counter(await db.scalars(select(MKNotification.type)))


@pytest.fixture
async def asked(db_session) -> tuple[int, int]:
    """A request waiting for a decision, and who decides."""
    alice, _ = await make_portal_user(db_session, username="alice")
    ada, _ = await make_portal_user(db_session, username="ada", role="admin")
    request = MediaRequest(user_id=alice.id, tmdb_id=12345, media_type="movie", title="Test Movie", status="pending")
    db_session.add(request)
    await db_session.commit()
    return request.id, ada.id


def _decide(asked, status: str, **more):
    return lambda db: update_request_status(db, asked[0], status, asked[1], **more)


@needs_postgres
@pytest.mark.parametrize("times", range(3))
async def test_approved_twice_at_once_is_told_once(db_session, asked, times):
    answers = await at_once(db_session, *[_decide(asked, "approved")] * 4)
    assert all(answer["success"] for answer in answers)
    assert await _told(db_session) == {NOTIF_REQUEST_APPROVED: 1}


@needs_postgres
@pytest.mark.parametrize("times", range(3))
async def test_approved_and_refused_at_once_is_one_of_them(db_session, asked, times):
    answers = await at_once(db_session, _decide(asked, "approved"), _decide(asked, "rejected"))
    assert sorted(answer.get("error", "") for answer in answers) == ["", "already_decided"]
    [(kind, count)] = (await _told(db_session)).items()
    status = await db_session.scalar(select(MediaRequest.status))
    assert (kind, count) == ({"approved": NOTIF_REQUEST_APPROVED, "rejected": NOTIF_REQUEST_REJECTED}[status], 1)


@needs_postgres
@pytest.mark.parametrize("times", range(3))
async def test_approved_while_it_is_deleted(db_session, asked, times):
    decided, deleted = await at_once(db_session, _decide(asked, "approved"), lambda db: delete_request(db, asked[0]))
    assert deleted == DONE
    assert decided.get("error", "not_found") == "not_found"
    assert await db_session.scalar(select(func.count(MediaRequest.id))) == 0


async def test_a_page_left_open_undoes_no_decision(client, db_session, asked):
    """The title came meanwhile: approving it from the page that still shows it pending told its requester again."""
    client.cookies.set(PORTAL_COOKIE, portal_token("ada"))
    await update_request_status(db_session, asked[0], "available", asked[1], force=True)
    before = await _told(db_session)
    assert before == {NOTIF_REQUEST_AVAILABLE: 1}

    async def put(**body):
        answer = await client.put(f"/api/portal/requests/{asked[0]}/status", json=body)
        return answer.status_code, answer.json().get("detail")

    assert await put(status="approved", expected="pending") == (409, "already_decided")
    assert await put(status="rejected", reason="No", expected="pending") == (409, "already_decided")
    assert await put(status="available", expected="pending") == (200, None)  # the same decision
    assert (await put(status="approved", expected="lost"))[0] == 422
    assert await _told(db_session) == before
    # Seen as it is, the availability can still be undone.
    assert await put(status="approved", expected="available") == (200, None)
    assert await db_session.scalar(select(MediaRequest.status)) == "approved"


@needs_postgres
@pytest.mark.parametrize("times", range(3))
async def test_a_problem_resolved_twice_at_once_is_told_once(db_session, times):
    alice, _ = await make_portal_user(db_session, username="alice")
    ticket = Ticket(user_id=alice.id, media_title="Test Movie", media_type="movie", issue_type="audio", description="No sound", status="open")
    db_session.add(ticket)
    await db_session.commit()
    answers = await at_once(db_session, *[lambda db: update_ticket_status(db, ticket.id, "resolved")] * 3)
    assert answers == [DONE] * 3
    assert await _told(db_session) == {NOTIF_TICKET_RESOLVED: 1}


async def _evening(db, seats: int, guests: int, *, kind: str = "public", status: str | None = None) -> tuple[int, int, list[int]]:
    """An event, its host and its guests, invited if a status is given."""
    host, _ = await make_portal_user(db, username="host")
    members = [(await make_portal_user(db, username=f"guest{n:02}"))[0].id for n in range(guests)]
    event = MKEvent(
        creator_user_id=host.id, title="Test Movie night", kind=kind, status=EventStatus.SCHEDULED.value, max_participants=seats,
        tmdb_ids=[{"tmdb_id": 12345, "media_type": "movie", "title": "Test Movie"}], scheduled_at=datetime.now(UTC) + timedelta(days=1),
    )
    db.add(event)
    await db.flush()
    if status:
        db.add_all(MKEventInvitation(event_id=event.id, user_id=member, status=status, invite_count=1) for member in members)
    await db.commit()
    return event.id, host.id, members


def _accept(event: int, member: int):
    return lambda db: respond(db, event, member, "accept")


@needs_postgres
@pytest.mark.parametrize("invited", [None, InvitationStatus.PENDING.value], ids=["open to all", "invited"])
async def test_no_more_members_than_seats_answer_at_once(db_session, invited):
    event, _, members = await _evening(db_session, 5, 12, status=invited)
    answers = await at_once(db_session, *[_accept(event, member) for member in members])
    assert Counter(answer.get("error") for answer in answers) == {None: 5, "event_full": 7}
    accepted = select(func.count(MKEventInvitation.id)).where(MKEventInvitation.status == InvitationStatus.ACCEPTED.value)
    assert await db_session.scalar(accepted) == 5


@needs_postgres
@pytest.mark.parametrize("decision, told", [("accept", NOTIF_EVENT_ACCEPTED), ("decline", NOTIF_EVENT_DECLINED)])
async def test_an_invitation_answered_twice_at_once_is_told_once(db_session, decision, told):
    event, _, [alice] = await _evening(db_session, 5, 1, status=InvitationStatus.PENDING.value)
    answers = await at_once(db_session, *[lambda db: respond(db, event, alice, decision)] * 3)
    assert answers == [{"ok": True, "conflict": False}] * 3
    assert await _told(db_session) == {told: 1}


async def test_an_answer_that_changes_is_told_again(db_session):
    event, _, [alice] = await _evening(db_session, 5, 1, status=InvitationStatus.PENDING.value)
    for decision in ("accept", "accept", "decline", "decline", "accept"):
        assert (await respond(db_session, event, alice, decision))["ok"]
    assert await _told(db_session) == {NOTIF_EVENT_ACCEPTED: 2, NOTIF_EVENT_DECLINED: 1}


@needs_postgres
async def test_an_event_cancelled_twice_at_once_is_told_once(db_session):
    event, host, members = await _evening(db_session, 9, 3, status=InvitationStatus.ACCEPTED.value)
    answers = await at_once(db_session, *[lambda db: cancel_event(db, event, host)] * 3)
    assert Counter(answer.get("error") for answer in answers) == {None: 1, "not_cancellable": 2}
    assert await _told(db_session) == {NOTIF_EVENT_CANCELLED: len(members)}


@needs_postgres
@pytest.mark.parametrize("times", range(4))
async def test_who_accepts_an_event_being_cancelled_is_told_or_refused(db_session, times):
    event, host, [alice] = await _evening(db_session, 9, 1, status=InvitationStatus.PENDING.value)
    _, answer = await at_once(db_session, lambda db: cancel_event(db, event, host), _accept(event, alice))
    told = (await _told(db_session))[NOTIF_EVENT_CANCELLED]
    assert (answer.get("error"), told) in {(None, 1), ("event_ended", 0)}
