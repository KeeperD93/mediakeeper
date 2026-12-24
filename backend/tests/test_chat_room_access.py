"""Membership gate on chat rooms.

Today the lounge is the only seeded room and every chat-enabled user
gets in. The schema, however, supports request-linked and event-linked
rooms — once those land, ``user_can_access_room`` becomes the single
chokepoint. These tests pin the contract:

* ``lounge`` (default) — accessible to any chat-enabled user.
* unknown room types — refused. Future room types must opt into the
  allow-list explicitly so a forgotten branch cannot leak access.
* unknown ``room_id`` — refused (no information leak about existence).

Nothing else holds a message back but the chat switches of the account: the old
« mute », which no screen offered and no route could write, is gone.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from api.portal.chat import ReportMessage, SendMessage
from models.portal.chat import ChatMute, ChatRoom
from services.portal import chat as chat_svc
from services.portal.profiles import get_or_create_profile


def test_chat_schemas_reject_unknown_fields():
    with pytest.raises(ValidationError):
        SendMessage(content="hi", bogus=1)
    with pytest.raises(ValidationError):
        ReportMessage(reason="spam", bogus=1)


@pytest.mark.asyncio
async def test_user_can_access_room_returns_true_for_lounge(db_session):
    """The seeded lounge stays accessible to keep the FAB chat working."""
    room = ChatRoom(type="lounge", name="lounge")
    db_session.add(room)
    await db_session.commit()
    await db_session.refresh(room)

    assert await chat_svc.user_can_access_room(db_session, room.id, user_id=42) is True


@pytest.mark.asyncio
async def test_user_can_access_room_refuses_unknown_type(db_session):
    """Any other room type defaults to refused — fail-closed posture."""
    room = ChatRoom(type="event", name="party-room-7")
    db_session.add(room)
    await db_session.commit()
    await db_session.refresh(room)

    assert await chat_svc.user_can_access_room(db_session, room.id, user_id=42) is False


@pytest.mark.asyncio
async def test_user_can_access_room_refuses_unknown_id(db_session):
    """A non-existent room_id returns False, not an exception. Prevents
    leaking room existence through error shape."""
    assert await chat_svc.user_can_access_room(db_session, 99_999, user_id=42) is False


@pytest.mark.asyncio
async def test_send_message_refuses_when_room_is_private(client, admin_user, db_session, portal_login):
    """``POST /chat/rooms/{room_id}/messages`` must return an error when
    the user is not allowed in the room — even if they are chat-enabled."""
    await portal_login(client)

    profile = await get_or_create_profile(db_session, admin_user)
    profile.role = "admin"
    profile.chat_enabled = True
    profile.can_chat = True
    profile.account_active = True
    db_session.add(profile)

    private_room = ChatRoom(type="event", name="party-room-7")
    db_session.add(private_room)
    await db_session.commit()
    await db_session.refresh(private_room)

    r = await client.post(
        f"/api/portal/chat/rooms/{private_room.id}/messages",
        json={"content": "trying to crash the party"},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_get_messages_refuses_when_room_is_private(client, admin_user, db_session, portal_login):
    """Same gate on the read path — listing a private room's history
    from a non-member returns 403, not the messages."""
    await portal_login(client)

    profile = await get_or_create_profile(db_session, admin_user)
    profile.role = "admin"
    profile.chat_enabled = True
    profile.can_chat = True
    profile.account_active = True
    db_session.add(profile)

    private_room = ChatRoom(type="event", name="party-room-8")
    db_session.add(private_room)
    await db_session.commit()
    await db_session.refresh(private_room)

    r = await client.get(f"/api/portal/chat/rooms/{private_room.id}/messages")
    assert r.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["mute", "unmute"])
async def test_the_mute_routes_are_gone(client, admin_user, portal_login, action):
    await portal_login(client)
    r = await client.post(
        f"/api/portal/admin/users/{admin_user.id}/{action}",
        json={"muted_until": "2030-01-02T03:04:05Z"},
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_a_mute_left_in_the_database_holds_nothing_back_and_stays_there(db_session, make_user):
    """Only a hand-written row can exist: it no longer counts, and it is not erased."""
    member = await make_user("alice", role="viewer")
    room = ChatRoom(type="lounge", name="lounge")
    db_session.add_all([room, ChatMute(user_id=member.id, muted_until=datetime.now(UTC) + timedelta(days=30))])
    await db_session.commit()

    result = await chat_svc.send_message(db_session, room.id, member.id, "Bonsoir")

    assert result["message"]["content"] == "Bonsoir"
    assert (await db_session.execute(select(ChatMute.user_id))).scalars().all() == [member.id]
