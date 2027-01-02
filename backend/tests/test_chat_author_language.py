"""A provisional pseudo in the chat reads in the language of whoever reads it.

One broadcast reaches everybody, so it carries the pseudo in each language, under the
same key a reload answers with. The key pages already open read does not change.
"""
import json

import pytest
import pytest_asyncio
from sqlalchemy import update

import api.portal.chat as chat
from models.portal.chat import ChatMessage
from services.portal._pseudo_words import PSEUDO_LANGUAGES, generate_pseudo
from tests._chat_ws_helpers import (
    ChatPeer,
    chat_token,
    leave,
    open_socket,
    seed_lounge,
    wait_until,
)
from tests._portal_profile_helpers import make_portal_user


@pytest_asyncio.fixture
async def lounge(db_session, make_user, monkeypatch):
    async def _no_achievements(*_args, **_more):
        return None

    monkeypatch.setattr(chat, "safe_check_all_achievements_in_new_session", _no_achievements)
    _, room = await seed_lounge(db_session, make_user, monkeypatch)
    return room


def _received(peer: ChatPeer) -> list[dict]:
    return [json.loads(m["text"])["data"] for m in peer.sent if m["type"] == "websocket.send"]


async def _say_and_reload(client, db, room, author: str, through: str) -> tuple[dict, dict]:
    """The message a reader gets live, and the same one once they reload in English."""
    reader = ChatPeer(chat_token("chatter_b"), room.id)
    t_reader = await open_socket(reader, room.id)
    if through == "socket":
        writer = ChatPeer(chat_token(author), room.id)
        t_writer = await open_socket(writer, room.id)
        await writer.say("hello")
        await wait_until(lambda: _received(reader))
        await leave((writer, t_writer))
    else:
        client.cookies.set("rq_token", chat_token(author))
        sent = await client.post(
            f"/api/portal/chat/rooms/{room.id}/messages",
            json={"content": "hello"}, headers={"x-mk-locale": "fr"},
        )
        assert sent.status_code == 200, sent.text
        await wait_until(lambda: _received(reader))
    await leave((reader, t_reader))
    # SQLite keeps the column's "false" default as a word, which no history query matches.
    await db.execute(update(ChatMessage).values(deleted=False))
    await db.commit()
    client.cookies.set("rq_token", chat_token("chatter_b"))
    reloaded = await client.get(
        f"/api/portal/chat/rooms/{room.id}/messages", headers={"x-mk-locale": "en"},
    )
    return _received(reader)[0], reloaded.json()["items"][0]


@pytest.mark.parametrize("through", ["request", "socket"])
async def test_a_provisional_pseudo_reaches_every_reader_in_their_language(
    client, db_session, lounge, through,
):
    author, _ = await make_portal_user(
        db_session, username="carol_login", display_name="carol_login", must_set=True,
    )

    live, reloaded = await _say_and_reload(client, db_session, lounge, author.username, through)

    in_each = {lang: generate_pseudo(author.id, lang) for lang in PSEUDO_LANGUAGES}
    assert live["user_names"] == reloaded["user_names"] == in_each
    # What a page loaded before the update reads: still a name, never the sign-in one.
    assert live["user_name"] == in_each["fr"]
    assert reloaded["user_name"] == in_each["en"]
    assert "carol_login" not in json.dumps([live, reloaded])


async def test_a_chosen_name_is_the_same_for_everybody(client, db_session, lounge):
    author, _ = await make_portal_user(db_session, username="carol_login", display_name="Carol")

    live, reloaded = await _say_and_reload(client, db_session, lounge, author.username, "request")

    for message in (live, reloaded):
        assert (message["user_name"], message["user_names"]) == ("Carol", None)
