"""The name a chat notice carries: the public one, in the language of whoever reads it.

A profile that still owes a name holds the sign-in name in storage: it stays there.
"""
import pytest
from sqlalchemy import update

from constants.notifications import NOTIF_CHAT_MENTION, NOTIF_CHAT_MESSAGE_REPORTED
from models.portal.chat import ChatMessage
from models.portal.profile import UserProfile
from services.portal import chat as chat_svc
from services.portal import chat_reports
from services.portal._pseudo_words import generate_pseudo
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import make_portal_user

LOGIN = "carol-sign-in"


@pytest.fixture(params=["viewer", "admin"])
async def carol(db_session, request) -> int:
    user, _ = await make_portal_user(
        db_session, username=LOGIN, display_name=LOGIN, must_set=True, role=request.param,
    )
    return user.id


async def _reader(db, username: str, name: str, **profile_fields) -> int:
    user, _ = await make_portal_user(db, username=username, display_name=name)
    # Written out: SQLite holds the server-side defaults of these flags as text.
    await db.execute(
        update(UserProfile).where(UserProfile.user_id == user.id)
        .values({"chat_enabled": True, "can_chat": True, **profile_fields})
    )
    await db.commit()
    return user.id


async def _lounge(db) -> int:
    return (await chat_svc.get_or_create_room(db, "lounge", chat_svc.DEFAULT_LOUNGE_NAME)).id


@pytest.mark.asyncio
async def test_a_mention_names_its_author_in_the_language_of_each_reader(db_session, carol):
    room_id = await _lounge(db_session)
    alice = await _reader(db_session, "alice", "Alice", language="en")
    bob = await _reader(db_session, "bob", "Bob", language="fr")
    dave = await _reader(db_session, "dave", "Dave", language=None)  # the portal's own

    await chat_svc.send_message(db_session, room_id, carol, "Alice, Bob, Dave ?", lang="en")

    names = {n.user_id: n.payload["from"] for n in await told(db_session, NOTIF_CHAT_MENTION)}
    french, english = generate_pseudo(carol, "fr"), generate_pseudo(carol, "en")
    assert names == {alice: english, bob: french, dave: french}


@pytest.mark.asyncio
async def test_a_moderator_never_reads_the_sign_in_name_of_a_reporter(db_session, carol):
    room_id = await _lounge(db_session)
    bob = await _reader(db_session, "bob", "Bob")
    alice = await _reader(db_session, "alice", "Alice", role="moderator", language="en")
    dave = await _reader(db_session, "dave", "Dave", role="moderator", language="fr")
    message = ChatMessage(room_id=room_id, user_id=bob, content="Hello")
    db_session.add(message)
    await db_session.commit()

    await chat_reports.report_message(db_session, message.id, carol)

    names = {
        n.user_id: n.payload["reporter_name"]
        for n in await told(db_session, NOTIF_CHAT_MESSAGE_REPORTED)
    }
    assert names == {alice: generate_pseudo(carol, "en"), dave: generate_pseudo(carol, "fr")}


@pytest.mark.asyncio
async def test_a_chosen_name_is_told_as_it_was_chosen(db_session):
    room_id = await _lounge(db_session)
    bob = await _reader(db_session, "bob", "Bob")
    await _reader(db_session, "alice", "Alice", role="moderator", language="en")
    message = ChatMessage(room_id=room_id, user_id=bob, content="Hello")
    db_session.add(message)
    await db_session.commit()

    erin = await _reader(db_session, "erin", "Erin")
    await chat_reports.report_message(db_session, message.id, erin)

    [line] = await told(db_session, NOTIF_CHAT_MESSAGE_REPORTED)
    assert line.payload["reporter_name"] == "Erin"
