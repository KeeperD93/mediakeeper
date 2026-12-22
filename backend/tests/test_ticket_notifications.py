"""Who hears of a ticket, and that an answer and a settled ticket make one notification."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

from constants.notifications import (
    NOTIF_TICKET_ANSWERED,
    NOTIF_TICKET_CREATED,
    NOTIF_TICKET_REPLIED,
    NOTIF_TICKET_RESOLVED,
    TICKET_NEWS_WINDOW_SECONDS,
)
from constants.push import SENT, VAPID_SUBJECT_SETTING
from models.portal.event import MKNotification
from models.portal.notification_settings import UserNotificationSettings
from models.portal.push_subscription import PushSubscription
from models.portal.ticket import Ticket, TicketReply
from models.user import User
from services.portal import notifications as notifs
from services.portal.notification_prefs import save_choices
from services.portal.push import _dispatch, ensure_keys
from services.portal.tickets import add_reply, create_ticket, update_ticket_status
from services.settings._kv import set_settings_map
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import make_portal_user

BROKEN = {
    "media_title": "Test Movie", "media_type": "other", "issue_type": "audio",
    "description": "The sound is late",
}


@pytest.fixture
async def people(db_session):
    """A member, two administrators and a moderator."""
    return {
        name: (await make_portal_user(db_session, username=name, role=role))[0].id
        for name, role in (
            ("alice", "viewer"), ("owner", "admin"), ("helper", "admin"), ("mod", "moderator"),
        )
    }


@pytest.fixture
async def ticket(db_session, people) -> int:
    return (await create_ticket(db_session, people["alice"], BROKEN))["id"]


async def _answer(db, ticket: int, people: dict) -> None:
    assert (await add_reply(db, ticket, people["owner"], "Fixed", is_admin=True))["success"]


async def _bell_of(db, user_id: int) -> list[tuple[str, int]]:
    rows = await db.scalars(
        select(MKNotification)
        .where(MKNotification.user_id == user_id).order_by(MKNotification.id)
    )
    return [(row.type, row.payload["ticket_id"]) for row in rows]


async def _age(db, kind: str) -> None:
    """What was told is no longer fresh."""
    long_ago = datetime.now(UTC) - timedelta(seconds=TICKET_NEWS_WINDOW_SECONDS + 5)
    await db.execute(
        update(MKNotification).where(MKNotification.type == kind).values(created_at=long_ago)
    )


async def _titles(send, running) -> list[str]:
    """What the phone rang for, once everything left running is over."""
    for left in running:
        await left
    return [call.kwargs["payload"]["title"] for call in send.await_args_list]


@pytest.mark.asyncio
async def test_a_new_ticket_goes_to_the_administrators_who_can_still_sign_in(db_session, people):
    await db_session.execute(
        update(User).where(User.id == people["helper"]).values(is_active=False)
    )

    ticket = (await create_ticket(db_session, people["alice"], BROKEN))["id"]

    lines = await told(db_session, NOTIF_TICKET_CREATED)
    assert [line.user_id for line in lines] == [people["owner"]]
    assert lines[0].payload == {
        "ticket_id": ticket, "title": "Test Movie", "tmdb_id": None, "media_type": "other",
        "issue_type": "audio", "priority": "minor", "requester_id": people["alice"],
    }


@pytest.mark.asyncio
async def test_what_its_author_answers_goes_to_the_administrators(db_session, people, ticket):
    assert (await add_reply(db_session, ticket, people["alice"], "Still late"))["success"]

    lines = await told(db_session, NOTIF_TICKET_ANSWERED)
    # Not to its author, nor to the moderator, who does not see the tickets.
    assert [line.user_id for line in lines] == [people["owner"], people["helper"]]
    assert lines[0].payload == {
        "ticket_id": ticket, "title": "Test Movie", "tmdb_id": None, "media_type": "other",
    }
    assert await told(db_session, NOTIF_TICKET_REPLIED) == []


@pytest.mark.asyncio
async def test_an_administrator_s_words_tell_the_others_on_their_own_ticket_alone(
    db_session, people, ticket
):
    await _answer(db_session, ticket, people)
    assert await told(db_session, NOTIF_TICKET_ANSWERED) == []

    own = (await create_ticket(db_session, people["owner"], BROKEN))["id"]
    await add_reply(db_session, own, people["owner"], "Still late", is_admin=True)

    lines = await told(db_session, NOTIF_TICKET_ANSWERED)
    assert [line.user_id for line in lines] == [people["helper"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("answered_first", [True, False])
async def test_an_answer_and_its_settling_at_once_make_one_line(
    db_session, people, ticket, answered_first
):
    if answered_first:
        await _answer(db_session, ticket, people)
    await update_ticket_status(db_session, ticket, "resolved")
    if not answered_first:
        await _answer(db_session, ticket, people)

    assert await _bell_of(db_session, people["alice"]) == [(NOTIF_TICKET_RESOLVED, ticket)]
    # Only the line goes: the answer itself is on the ticket.
    assert len((await db_session.scalars(select(TicketReply))).all()) == 1


@pytest.mark.asyncio
async def test_an_answer_after_the_member_read_that_it_is_settled_is_told(
    db_session, people, ticket, phone
):
    send, running = phone
    await update_ticket_status(db_session, ticket, "resolved")
    await notifs.mark_all_read(db_session, people["alice"])
    await db_session.commit()

    await _answer(db_session, ticket, people)

    assert await _bell_of(db_session, people["alice"]) == [
        (NOTIF_TICKET_RESOLVED, ticket), (NOTIF_TICKET_REPLIED, ticket),
    ]
    assert await _titles(send, running) == ["Une réponse à votre problème"]


@pytest.mark.asyncio
async def test_an_answer_already_read_is_not_taken_back(db_session, people, ticket):
    await _answer(db_session, ticket, people)
    await notifs.mark_all_read(db_session, people["alice"])

    await update_ticket_status(db_session, ticket, "resolved")

    assert await _bell_of(db_session, people["alice"]) == [
        (NOTIF_TICKET_REPLIED, ticket), (NOTIF_TICKET_RESOLVED, ticket),
    ]


@pytest.mark.asyncio
async def test_settled_by_mistake_then_answered_the_member_hears_the_answer_alone(
    db_session, people, ticket, phone
):
    send, running = phone
    await update_ticket_status(db_session, ticket, "resolved")
    await _tell_somebody_else(db_session, people)
    await update_ticket_status(db_session, ticket, "in_progress")
    assert await _bell_of(db_session, people["alice"]) == []

    await _answer(db_session, ticket, people)

    assert await _bell_of(db_session, people["alice"]) == [(NOTIF_TICKET_REPLIED, ticket)]
    assert await _titles(send, running) == ["Une réponse à votre problème"]


async def _tell_somebody_else(db, people: dict) -> None:
    """A later line, or SQLite would give the number of one taken back to the next."""
    await notifs.create(db, people["owner"], NOTIF_TICKET_CREATED, {"ticket_id": 0})


@pytest.mark.asyncio
@pytest.mark.parametrize("answered_first", [True, False])
async def test_an_answer_hidden_by_a_mistaken_settling_comes_back_once_put_right(
    db_session, people, ticket, phone, answered_first
):
    send, running = phone
    if answered_first:
        await _answer(db_session, ticket, people)
        await _tell_somebody_else(db_session, people)
    await update_ticket_status(db_session, ticket, "resolved")
    await _tell_somebody_else(db_session, people)
    if not answered_first:
        await _answer(db_session, ticket, people)

    await update_ticket_status(db_session, ticket, "in_progress")

    assert await _bell_of(db_session, people["alice"]) == [(NOTIF_TICKET_REPLIED, ticket)]
    assert await _titles(send, running) == ["Une réponse à votre problème"]


@pytest.mark.asyncio
async def test_what_comes_back_is_an_answer_of_somebody_else_not_told_already(
    db_session, people, ticket
):
    # Told and read, then a word of its author's own: nothing is left to say.
    await _answer(db_session, ticket, people)
    await notifs.mark_all_read(db_session, people["alice"])
    await add_reply(db_session, ticket, people["alice"], "Still late")
    await update_ticket_status(db_session, ticket, "resolved")
    await _tell_somebody_else(db_session, people)
    await update_ticket_status(db_session, ticket, "in_progress")
    assert await _bell_of(db_session, people["alice"]) == [(NOTIF_TICKET_REPLIED, ticket)]

    # The one written while the ticket passed for settled is another matter.
    await update_ticket_status(db_session, ticket, "resolved")
    await _tell_somebody_else(db_session, people)
    await _answer(db_session, ticket, people)
    await update_ticket_status(db_session, ticket, "in_progress")
    assert await _bell_of(db_session, people["alice"]) == [(NOTIF_TICKET_REPLIED, ticket)] * 2


@pytest.mark.asyncio
async def test_an_old_answer_does_not_come_back(db_session, people, ticket):
    await _answer(db_session, ticket, people)
    await db_session.execute(delete(MKNotification))
    long_ago = datetime.now(UTC) - timedelta(seconds=2 * TICKET_NEWS_WINDOW_SECONDS + 5)
    await db_session.execute(update(TicketReply).values(created_at=long_ago))
    await update_ticket_status(db_session, ticket, "resolved")

    await update_ticket_status(db_session, ticket, "in_progress")

    assert await _bell_of(db_session, people["alice"]) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("steps", [("resolved", "closed"), ("closed", "resolved")])
async def test_a_ticket_settled_twice_over_is_told_once(db_session, people, ticket, phone, steps):
    send, running = phone
    for step in steps:
        await update_ticket_status(db_session, ticket, step)

    assert await _bell_of(db_session, people["alice"]) == [(NOTIF_TICKET_RESOLVED, ticket)]
    assert await _titles(send, running) == ["Votre problème est traité"]


@pytest.mark.asyncio
async def test_what_a_member_was_told_a_while_ago_stays_on_their_bell(db_session, people, ticket):
    await update_ticket_status(db_session, ticket, "resolved")
    await _age(db_session, NOTIF_TICKET_RESOLVED)

    await update_ticket_status(db_session, ticket, "in_progress")

    assert await _bell_of(db_session, people["alice"]) == [(NOTIF_TICKET_RESOLVED, ticket)]


@pytest.mark.asyncio
async def test_an_older_answer_and_that_of_another_ticket_stay(db_session, people, ticket):
    other = (await create_ticket(db_session, people["alice"], BROKEN))["id"]
    await _answer(db_session, ticket, people)
    await _age(db_session, NOTIF_TICKET_REPLIED)
    await _answer(db_session, other, people)

    await update_ticket_status(db_session, ticket, "resolved")

    assert await _bell_of(db_session, people["alice"]) == [
        (NOTIF_TICKET_REPLIED, ticket), (NOTIF_TICKET_REPLIED, other),
        (NOTIF_TICKET_RESOLVED, ticket),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("answered_first", [True, False])
async def test_a_member_told_of_answers_alone_keeps_the_answer(
    db_session, people, ticket, answered_first
):
    db_session.add(UserNotificationSettings(
        user_id=people["alice"], situations={NOTIF_TICKET_RESOLVED: False},
    ))
    await db_session.commit()

    if answered_first:
        await _answer(db_session, ticket, people)
    await update_ticket_status(db_session, ticket, "closed")
    if not answered_first:
        await _answer(db_session, ticket, people)

    assert await _bell_of(db_session, people["alice"]) == [(NOTIF_TICKET_REPLIED, ticket)]


@pytest.mark.asyncio
async def test_a_step_on_the_way_tells_nothing_and_keeps_the_answer(db_session, people, ticket):
    await _answer(db_session, ticket, people)

    await update_ticket_status(db_session, ticket, "in_progress")

    assert await _bell_of(db_session, people["alice"]) == [(NOTIF_TICKET_REPLIED, ticket)]


@pytest.mark.asyncio
async def test_a_bell_that_breaks_costs_neither_the_ticket_nor_its_answer(
    db_session, people, monkeypatch
):
    broken = AsyncMock(side_effect=RuntimeError("synthetic failure"))
    monkeypatch.setattr(notifs, "create", broken)
    monkeypatch.setattr(notifs, "create_many", broken)

    ticket = (await create_ticket(db_session, people["alice"], BROKEN))["id"]
    await _answer(db_session, ticket, people)
    assert (await update_ticket_status(db_session, ticket, "resolved"))["success"]

    assert broken.await_count == 3
    status = await db_session.scalar(select(Ticket.status).where(Ticket.id == ticket))
    assert status == "resolved"
    assert len((await db_session.scalars(select(TicketReply))).all()) == 1


@pytest.fixture
async def phone(db_session, people, monkeypatch) -> tuple[AsyncMock, list]:
    """The member's phone, and what a commit leaves running, to be awaited by hand."""
    await ensure_keys(db_session)
    await set_settings_map(db_session, {VAPID_SUBJECT_SETTING: "mailto:admin@example.invalid"})
    db_session.add(PushSubscription(
        user_id=people["alice"], endpoint="https://push.example.net/push/alice",
        p256dh="k", auth="a",
    ))
    await db_session.commit()
    send, running = AsyncMock(return_value=SENT), []
    monkeypatch.setattr(_dispatch, "send_to_device", send)
    monkeypatch.setattr(_dispatch, "TICKET_NEWS_WINDOW_SECONDS", 0)
    monkeypatch.setattr(_dispatch, "safe_create_task", lambda coro, **_: running.append(coro))
    monkeypatch.setattr(_dispatch, "AsyncSessionLocal", sessionmaker(
        bind=db_session.bind, class_=AsyncSession, expire_on_commit=False,
    ))
    return send, running


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("settled", "titles"),
    [(True, ["Votre problème est traité"]), (False, ["Une réponse à votre problème"])],
)
async def test_the_phone_gets_one_message_for_both(
    db_session, people, ticket, phone, settled, titles
):
    send, running = phone
    await _answer(db_session, ticket, people)
    if settled:
        await update_ticket_status(db_session, ticket, "resolved")

    assert await _titles(send, running) == titles
    assert send.await_args.kwargs["payload"]["url"] == f"/portal/tickets/{ticket}"


@pytest.mark.asyncio
async def test_what_its_reader_turned_off_meanwhile_does_not_ring(
    db_session, people, ticket, phone
):
    send, running = phone
    await _answer(db_session, ticket, people)
    await save_choices(db_session, people["alice"], {NOTIF_TICKET_REPLIED: False})

    assert await _titles(send, running) == []
    assert await _bell_of(db_session, people["alice"]) == [(NOTIF_TICKET_REPLIED, ticket)]


@pytest.mark.asyncio
async def test_an_answer_read_on_the_bell_meanwhile_does_not_ring(
    db_session, people, ticket, phone
):
    send, running = phone
    await _answer(db_session, ticket, people)
    await notifs.mark_all_read(db_session, people["alice"])
    await db_session.commit()

    assert await _titles(send, running) == []
