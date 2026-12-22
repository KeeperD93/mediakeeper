"""A member hears when a chat message writes their whole name, whatever its case
and accents; never the author, never someone the chat is closed to."""
import pytest
from sqlalchemy import select, update

from constants.notifications import NOTIF_CHAT_MENTION
from models.portal.chat import ChatMessage, ChatRoom
from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from services.portal import chat as chat_svc
from services.portal import chat_mentions
from services.portal import notifications as notifs
from services.portal._pseudo_words import generate_pseudo
from tests._detached_notices_helpers import told
from tests._portal_profile_helpers import make_portal_user


@pytest.fixture
async def lounge(db_session) -> ChatRoom:
    return await chat_svc.get_or_create_room(db_session, "lounge", chat_svc.DEFAULT_LOUNGE_NAME)


async def _member(db, username: str, name: str, **profile_fields) -> int:
    user, _ = await make_portal_user(db, username=username, display_name=name)
    # Written out: SQLite holds the server-side defaults of these flags as text.
    await db.execute(
        update(UserProfile)
        .where(UserProfile.user_id == user.id)
        .values({"chat_enabled": True, "can_chat": True, **profile_fields})
    )
    await db.commit()
    return user.id


async def _named(db) -> list[int]:
    return [n.user_id for n in await told(db, NOTIF_CHAT_MENTION)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "text", "mentioned"),
    [
        ("Élodie", "Bonjour Élodie !", True),
        ("Élodie", "bonjour ELODIE, ça va ?", True),
        ("Elodie", "salut @élodie", True),
        ("Alice", "Alice", True),
        ("Alice", "(alice)", True),
        ("Alice", "Alicette arrive", False),
        ("Alice", "Malice", False),
        ("Alice", "alice_2", False),
        ("Bill", "Biil est passé", False),
        ("Jean Test", "merci jean test.", True),
        ("Jean Test", "merci Jean", False),
        ("A.B+C", "a.b+c est là", True),
        ("A.B+C", "aXb+c est là", False),
        ("Alice", "rien pour personne", False),
    ],
)
async def test_a_name_counts_when_it_is_whole(db_session, lounge, name, text, mentioned):
    author = await _member(db_session, "author", "Writer")
    reader = await _member(db_session, "reader", name)

    result = await chat_svc.send_message(db_session, lounge.id, author, text)

    assert result["success"] is True
    rows = await told(db_session, NOTIF_CHAT_MENTION)
    payload = {
        "from": "Writer", "author_id": author,
        "room_id": lounge.id, "message_id": result["message"]["id"],
    }
    assert [(n.user_id, n.payload) for n in rows] == ([(reader, payload)] if mentioned else [])


@pytest.mark.asyncio
async def test_a_longer_name_is_not_a_mention_of_the_shorter_one_inside_it(db_session, lounge):
    author = await _member(db_session, "author", "Writer")
    alice = await _member(db_session, "alice", "Alice")
    alice_rose = await _member(db_session, "alice-rose", "Alice-Rose")

    await chat_svc.send_message(db_session, lounge.id, author, "Alice-Rose est là")
    assert await _named(db_session) == [alice_rose]
    # Nor when nobody is to be told of the longer one: its own author signing,
    # or somebody who left the chat.
    await chat_svc.send_message(db_session, lounge.id, alice_rose, "signé Alice-Rose")
    await db_session.execute(
        update(UserProfile).where(UserProfile.user_id == alice_rose).values(chat_enabled=False)
    )
    await chat_svc.send_message(db_session, lounge.id, author, "Alice-Rose est partie")
    assert await _named(db_session) == [alice_rose]

    await chat_svc.send_message(db_session, lounge.id, author, "Alice-Rose et Alice")
    assert await _named(db_session) == [alice_rose, alice]


@pytest.mark.asyncio
async def test_one_author_rings_once_until_the_bell_is_read(db_session, lounge):
    author = await _member(db_session, "author", "Writer")
    other = await _member(db_session, "other", "Someone")
    alice = await _member(db_session, "alice", "Alice")

    for _ in range(3):
        await chat_svc.send_message(db_session, lounge.id, author, "Alice ?")
    assert await _named(db_session) == [alice]
    # Somebody else calling is news...
    await chat_svc.send_message(db_session, lounge.id, other, "Alice !")
    assert len(await _named(db_session)) == 2
    # ... and so is the first one, once she has read.
    await notifs.mark_all_read(db_session, alice)
    await db_session.commit()
    await chat_svc.send_message(db_session, lounge.id, author, "Alice ?")
    assert [n.payload["author_id"] for n in await told(db_session, NOTIF_CHAT_MENTION)] == [
        author, other, author,
    ]


@pytest.mark.asyncio
async def test_reading_the_chat_lets_the_next_mention_ring(db_session, lounge):
    author = await _member(db_session, "author", "Writer")
    alice = await _member(db_session, "alice", "Alice")
    carol = await _member(db_session, "carol", "Carol")
    first = await chat_svc.send_message(db_session, lounge.id, author, "Alice ? Carol ?")
    second = await chat_svc.send_message(db_session, lounge.id, author, "Alice ??")

    # Shown the first message only: the line stands for the second one too.
    await chat_svc.mark_room_read(db_session, alice, up_to=first["message"]["id"])
    await chat_svc.send_message(db_session, lounge.id, author, "Alice ???")
    assert await _named(db_session) == [alice, carol]

    await chat_svc.mark_room_read(db_session, alice)
    assert second["message"]["id"] < (await told(db_session, NOTIF_CHAT_MENTION))[0].payload["message_id"]
    assert [n.read for n in await told(db_session, NOTIF_CHAT_MENTION)] == [True, False]

    await chat_svc.send_message(db_session, lounge.id, author, "Alice ? Carol ?")
    assert await _named(db_session) == [alice, carol, alice]


@pytest.mark.asyncio
async def test_a_message_tells_a_member_once_however_often_it_names_them(db_session, lounge):
    author = await _member(db_session, "author", "Writer")
    alice = await _member(db_session, "alice", "Alice")

    await chat_svc.send_message(db_session, lounge.id, author, "Alice, alice, ALICE !")

    assert await _named(db_session) == [alice]


@pytest.mark.asyncio
async def test_writing_ones_own_name_tells_nobody(db_session, lounge):
    author = await _member(db_session, "author", "Writer")

    await chat_svc.send_message(db_session, lounge.id, author, "Writer a fini")

    assert await _named(db_session) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "closed", [{"chat_enabled": False}, {"can_chat": False}, {"account_active": False}],
    ids=["chat-off", "not-allowed", "no-access"],
)
async def test_someone_the_chat_is_closed_to_is_told_nothing(db_session, lounge, closed):
    author = await _member(db_session, "author", "Writer")
    await _member(db_session, "alice", "Alice", **closed)

    await chat_svc.send_message(db_session, lounge.id, author, "Alice ?")

    assert await _named(db_session) == []


@pytest.mark.asyncio
async def test_a_member_without_a_name_yet_answers_to_the_one_shown(db_session, lounge):
    author = await _member(db_session, "author", "Writer")
    silent = await _member(db_session, "sign-in-name", "sign-in-name", display_name_must_set=True)

    # The name in storage is their sign-in name: nobody sees it, so it names nobody.
    await chat_svc.send_message(db_session, lounge.id, author, "sign-in-name ?")
    assert await _named(db_session) == []

    for lang in ("fr", "en"):
        await chat_svc.send_message(db_session, lounge.id, author, generate_pseudo(silent, lang))
        await notifs.mark_all_read(db_session, silent)
    assert await _named(db_session) == [silent, silent]


@pytest.mark.asyncio
async def test_a_member_who_turned_the_line_off_is_told_nothing(db_session, lounge):
    author = await _member(db_session, "author", "Writer")
    alice = await _member(db_session, "alice", "Alice")
    db_session.add(UserNotificationSettings(user_id=alice, situations={NOTIF_CHAT_MENTION: False}))
    await db_session.commit()

    await chat_svc.send_message(db_session, lounge.id, author, "Alice ?")

    assert await _named(db_session) == []


@pytest.mark.asyncio
async def test_the_message_goes_out_even_when_the_mention_breaks(
    db_session, lounge, monkeypatch, caplog
):
    author = await _member(db_session, "author", "Writer")
    await _member(db_session, "alice", "Alice")

    async def refuses(*_args, **_kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(chat_mentions, "members_named_in", refuses)

    result = await chat_svc.send_message(db_session, lounge.id, author, "Alice ?")
    await db_session.rollback()

    assert result["message"]["content"] == "Alice ?"
    assert result["message"]["user_name"] == "Writer"
    assert await db_session.scalar(select(ChatMessage.content)) == "Alice ?"
    assert "synthetic failure" in caplog.text
