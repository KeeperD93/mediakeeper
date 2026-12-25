"""Whoever reported something hears once that it was handled: a bug or a
suggestion, approved or not, and a message of the chat."""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from constants.feedback import ERR_SEND_FAILED, VALIDATE_SENT
from constants.notifications import NOTIF_REPORT_HANDLED
from models.portal.chat import ChatMessage, ChatReport, ChatRoom
from models.portal.feedback_report import FeedbackReport
from services import feedback
from services.portal import notifications as notifs
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import (
    PORTAL_COOKIE,
    make_portal_user,
    portal_token,
)

CHAT = "/api/portal/admin/requests/chat"


async def _report(db, reporter_id: int | None) -> int:
    row = FeedbackReport(
        reporter_user_id=reporter_id, title="Test report", description="Test content",
        status="pending",
    )
    db.add(row)
    await db.commit()
    return row.id


async def _validate(db, report_id: int, *, sent: bool = True) -> str:
    config = {"enabled": True, "webhook_url": "https://hook.example.invalid", "discord_pseudo": ""}
    with patch.object(feedback, "get_feedback_config", AsyncMock(return_value=config)), \
         patch.object(feedback, "send_feedback_report", AsyncMock(return_value=sent)):
        return await feedback.validate_feedback_report(db, report_id)


async def _readers(db) -> list[tuple[int, dict]]:
    return [(n.user_id, n.payload) for n in await told(db, NOTIF_REPORT_HANDLED)]


@pytest.mark.asyncio
async def test_an_approved_report_is_told_once_to_its_author(db_session, make_user):
    alice = (await make_user("alice", role="viewer")).id
    report_id = await _report(db_session, alice)

    assert await _validate(db_session, report_id, sent=False) == ERR_SEND_FAILED
    assert await _readers(db_session) == []

    assert await _validate(db_session, report_id) == VALIDATE_SENT
    await _validate(db_session, report_id)
    assert await _readers(db_session) == [(alice, {"title": "Test report"})]


@pytest.mark.asyncio
async def test_a_report_turned_down_is_told_once_too(db_session, make_user):
    alice = await make_user("alice", role="viewer")
    report_id = await _report(db_session, alice.id)

    assert await feedback.reject_feedback_report(db_session, report_id) is True
    assert await feedback.reject_feedback_report(db_session, report_id) is False

    assert await _readers(db_session) == [(alice.id, {"title": "Test report"})]


@pytest.mark.asyncio
async def test_a_report_whose_author_is_gone_is_handled_all_the_same(db_session):
    assert await _validate(db_session, await _report(db_session, None)) == VALIDATE_SENT
    assert await feedback.reject_feedback_report(db_session, await _report(db_session, None))

    assert await _readers(db_session) == []


@pytest.mark.asyncio
async def test_a_report_is_handled_even_when_the_bell_breaks(db_session, make_user, monkeypatch):
    alice = await make_user("alice", role="viewer")
    report_id = await _report(db_session, alice.id)

    async def refuses(*_args, **_kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(notifs, "create", refuses)

    assert await _validate(db_session, report_id) == VALIDATE_SENT
    await db_session.rollback()
    assert await db_session.get(FeedbackReport, report_id, populate_existing=True) is None


@pytest.fixture
async def reported(db_session, admin_user):
    """A message two members and the administrator pointed at."""
    author, _ = await make_portal_user(db_session, username="author")
    reporters = [
        (await make_portal_user(db_session, username=name))[0].id for name in ("alice", "bob")
    ]
    room = ChatRoom(type="lounge", name="lounge")
    db_session.add(room)
    await db_session.flush()
    message = ChatMessage(room_id=room.id, user_id=author.id, content="Test message")
    db_session.add(message)
    await db_session.flush()
    reports = [
        ChatReport(message_id=message.id, reporter_id=user_id, handled=False)
        for user_id in (*reporters, admin_user.id, None)
    ]
    db_session.add_all(reports)
    await db_session.commit()
    return message.id, [report.id for report in reports], reporters


@pytest.mark.asyncio
async def test_a_dismissed_chat_report_tells_the_one_who_made_it_once(
    authed_client, db_session, reported
):
    _, report_ids, (alice, _) = reported

    for _ in range(2):
        response = await authed_client.post(f"{CHAT}/reports/{report_ids[0]}/dismiss")
        assert response.status_code == 200

    assert await _readers(db_session) == [(alice, {})]


@pytest.mark.asyncio
async def test_a_deleted_message_tells_everyone_who_pointed_at_it_but_the_one_who_acts(
    authed_client, db_session, reported
):
    message_id, report_ids, (alice, bob) = reported
    await authed_client.post(f"{CHAT}/reports/{report_ids[0]}/dismiss")

    for _ in range(2):
        assert (await authed_client.delete(f"{CHAT}/messages/{message_id}")).status_code == 200

    # Alice heard when her own report was dismissed: the deletion adds nothing.
    assert await _readers(db_session) == [(alice, {}), (bob, {})]


async def _delete_from_the_chat(client, db_session, message_id: int, username: str) -> None:
    client.cookies.set(PORTAL_COOKIE, portal_token(username))
    assert (await client.delete(f"/api/portal/chat/messages/{message_id}")).status_code == 200


async def _open_reports(db_session) -> int:
    db_session.expire_all()
    return len((await db_session.scalars(select(ChatReport).where(ChatReport.handled.is_(False)))).all())


@pytest.mark.asyncio
async def test_a_message_an_admin_deletes_from_the_chat_leaves_no_report_to_handle(client, db_session, reported):
    message_id, _, (alice, bob) = reported
    await make_portal_user(db_session, username="carol", role="admin")

    for _ in range(2):
        await _delete_from_the_chat(client, db_session, message_id, "carol")

    assert await _open_reports(db_session) == 0
    assert await _readers(db_session) == [(alice, {}), (bob, {})]


@pytest.mark.asyncio
async def test_an_author_who_takes_a_message_back_leaves_its_reports_to_the_admins(client, db_session, reported):
    message_id, report_ids, _ = reported

    await _delete_from_the_chat(client, db_session, message_id, "author")

    assert await _open_reports(db_session) == len(report_ids)
    assert await _readers(db_session) == []
