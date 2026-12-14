"""A staff member keeps their pseudo on member-facing surfaces, with a badge.

Each surface shows the admin's chosen pseudo (never a fixed "Administrateur"
label), carries ``badge = "admin"`` for staff and ``None`` for members, and
never reveals the admin's sign-in name, even when older provisioning stored
it as the pseudo.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from constants.staff_badge import STAFF_BADGE_ADMIN
from models.portal.chat import ChatMessage, ChatRoom
from models.portal.event import MKEvent, MKEventMessage
from models.portal.social import (
    PRIVACY_COLLABORATIVE,
    UserList,
    UserListContributor,
    UserListHistory,
)
from services.portal import chat as chat_svc
from services.portal import tickets as ticket_svc
from services.portal._pseudo_words import generate_pseudo
from services.portal.lists_admin import get_contributors, get_history
from services.portal.mk_events_chat import list_messages
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token

ADMIN_LOGIN = "alice_signin"

# (stored pseudo, chosen): a login stored by old provisioning is not a choice,
# and such a profile carries the "still owes a name" flag since migration 076.
ADMIN_NAMES = [(ADMIN_LOGIN, False), ("Alice", True)]


async def _admin_and_member(db_session, stored: str, chosen: bool = True):
    admin, _ = await make_portal_user(
        db_session, username=ADMIN_LOGIN, display_name=stored, role="admin",
        emby_user_id=None, must_set=not chosen,
    )
    member, _ = await make_portal_user(db_session, username="bob_signin", display_name="Bob")
    return admin, member


def _expected(admin, stored: str, chosen: bool) -> str:
    return stored if chosen else generate_pseudo(admin.id, "fr")


@pytest.mark.asyncio
@pytest.mark.parametrize(("stored", "chosen"), ADMIN_NAMES)
async def test_chat_history_and_send(db_session, stored, chosen):
    admin, member = await _admin_and_member(db_session, stored, chosen)
    room = ChatRoom(type="lounge", name="lounge")
    db_session.add(room)
    await db_session.commit()
    await db_session.refresh(room)
    db_session.add_all([
        ChatMessage(room_id=room.id, user_id=admin.id, content="Welcome", deleted=False),
        ChatMessage(room_id=room.id, user_id=member.id, content="Thanks", deleted=False),
    ])
    await db_session.commit()

    page = await chat_svc.get_messages(db_session, room.id, member.id, lang="fr")
    by_user = {m["user_id"]: m for m in page["items"]}
    assert by_user[admin.id]["user_name"] == _expected(admin, stored, chosen)
    assert by_user[admin.id]["badge"] == STAFF_BADGE_ADMIN
    assert (by_user[member.id]["user_name"], by_user[member.id]["badge"]) == ("Bob", None)

    sent = await chat_svc.send_message(db_session, room.id, admin.id, "Hello", lang="fr")
    assert sent["message"]["user_name"] == _expected(admin, stored, chosen)
    assert sent["message"]["badge"] == STAFF_BADGE_ADMIN
    assert ADMIN_LOGIN not in str(page) + str(sent)


@pytest.mark.asyncio
@pytest.mark.parametrize(("stored", "chosen"), ADMIN_NAMES)
async def test_event_room_chat(db_session, stored, chosen):
    admin, member = await _admin_and_member(db_session, stored, chosen)
    event = MKEvent(
        creator_user_id=member.id, title="Test Movie night", kind="private",
        tmdb_ids=[1], scheduled_at=datetime.now(UTC),
    )
    db_session.add(event)
    await db_session.commit()
    await db_session.refresh(event)
    db_session.add_all([
        MKEventMessage(event_id=event.id, user_id=admin.id, content="Popcorn ready"),
        MKEventMessage(event_id=event.id, user_id=member.id, content="Great"),
    ])
    await db_session.commit()

    items = (await list_messages(db_session, event.id, lang="fr"))["items"]
    by_user = {m["user_id"]: m for m in items}
    assert by_user[admin.id]["username"] == _expected(admin, stored, chosen)
    assert by_user[admin.id]["badge"] == STAFF_BADGE_ADMIN
    assert by_user[member.id]["badge"] is None
    assert ADMIN_LOGIN not in str(items)


@pytest.mark.asyncio
@pytest.mark.parametrize(("stored", "chosen"), ADMIN_NAMES)
async def test_ticket_thread_seen_by_its_requester(client, db_session, stored, chosen):
    admin, member = await _admin_and_member(db_session, stored, chosen)
    created = await ticket_svc.create_ticket(db_session, member.id, {
        "media_title": "Test Movie", "media_type": "movie",
        "issue_type": "audio", "description": "No sound",
    })
    await ticket_svc.add_reply(db_session, created["id"], admin.id, "On it", is_admin=True)

    client.cookies.set(PORTAL_COOKIE, portal_token(member.username))
    resp = await client.get(f"/api/portal/tickets/{created['id']}")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    author = body["replies"][0]["author"]
    assert author["display_name"] == _expected(admin, stored, chosen)
    assert author["badge"] == STAFF_BADGE_ADMIN
    assert (body["requester"]["display_name"], body["requester"]["badge"]) == ("Bob", None)
    # No sign-in name goes out, the requester's own included.
    assert ADMIN_LOGIN not in resp.text
    assert member.username not in resp.text


@pytest.mark.asyncio
@pytest.mark.parametrize(("stored", "chosen"), ADMIN_NAMES)
async def test_list_contributors_and_history(db_session, stored, chosen):
    admin, member = await _admin_and_member(db_session, stored, chosen)
    lst = UserList(user_id=member.id, name="Weekend", privacy=PRIVACY_COLLABORATIVE)
    db_session.add(lst)
    await db_session.commit()
    await db_session.refresh(lst)
    db_session.add_all([
        UserListContributor(list_id=lst.id, user_id=admin.id),
        UserListHistory(list_id=lst.id, user_id=admin.id, action="item_added", title="Test Movie"),
    ])
    await db_session.commit()

    contributors = await get_contributors(db_session, lst.id, lang="fr")
    history = await get_history(db_session, lst.id, member.id, lang="fr")
    for row in (contributors[0], history[0]):
        assert row["username"] == _expected(admin, stored, chosen)
        assert row["badge"] == STAFF_BADGE_ADMIN
    assert ADMIN_LOGIN not in str(contributors) + str(history)


@pytest.mark.asyncio
@pytest.mark.parametrize(("stored", "chosen"), ADMIN_NAMES)
async def test_list_owner_on_detail_and_public_feed(client, db_session, stored, chosen):
    admin, member = await _admin_and_member(db_session, stored, chosen)
    lst = UserList(user_id=admin.id, name="Staff picks", privacy=PRIVACY_COLLABORATIVE)
    db_session.add(lst)
    await db_session.commit()
    await db_session.refresh(lst)

    client.cookies.set(PORTAL_COOKIE, portal_token(member.username))
    detail = await client.get(f"/api/portal/lists/{lst.id}")
    feed = await client.get("/api/portal/lists/public")
    assert detail.status_code == feed.status_code == 200
    owner_views = [detail.json(), next(i for i in feed.json()["items"] if i["id"] == lst.id)]
    for view in owner_views:
        assert view["owner_username"] == _expected(admin, stored, chosen)
        assert view["owner_badge"] == STAFF_BADGE_ADMIN
    assert ADMIN_LOGIN not in detail.text + feed.text
