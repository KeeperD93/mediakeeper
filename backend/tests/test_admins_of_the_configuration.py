"""The names of ``MK_ADMIN_USERS`` decide of the portal as of the dashboard, for what is already open too:
pages, pictures, chat and phones."""
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy import select

from api.portal.chat import _ws_still_authorized
from core.security import hash_password
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription
from models.user import User
from services.portal import account_state
from services.portal.notification_audience import (
    open_accounts_by_role,
    portal_admins,
)
from services.portal.push._store import ready_devices
from tests._session_tokens import session_claims
from tests._signin_media_server_helpers import (
    ADMIN_PASSWORD,
    accepted,
    add_member,
    media_server,
    sign_in,
)

OPEN = {"pages": 200, "administration": 200, "pictures": 200, "chat": True, "phones": 1}
CLOSED = {"pages": 401, "administration": 401, "pictures": 401, "chat": False, "phones": 0}


@pytest.fixture
def listed(monkeypatch):
    """Writes the names in the configuration of the server."""
    def write(*names: str) -> None:
        monkeypatch.setenv("MK_ADMIN_USERS", ",".join(names))

    write("admin", "bob")
    return write


async def _with_a_phone(db, user: User) -> None:
    db.add(PushSubscription(user_id=user.id, endpoint=f"https://push.example.net/{user.username}", p256dh="k", auth="a"))
    await db.commit()


async def _what_is_open(client, db, user: User, cookie: str) -> dict:
    """All that the account has open on the portal."""
    user_id, name = user.id, user.username
    db.expire_all()
    client.cookies.clear()
    client.cookies.set("rq_token", cookie)
    with patch("api.core_routes.proxy_image", new=AsyncMock(return_value=(b"img", "image/jpeg"))):
        pages, administration, pictures = [
            (await client.get(f"/api/{page}")).status_code
            for page in ("portal/auth/me", "portal/admin/settings", "emby/image/1")
        ]
    return {
        "pages": pages, "administration": administration, "pictures": pictures,
        "chat": await _ws_still_authorized(db, session_claims(name, "portal"), None),
        # Nor what is sent to phones whose session is over.
        "phones": len((await ready_devices(db, [user_id], signed_out=True)).get(user_id, [])),
    }


@pytest.fixture
async def bob(client, db_session, listed):
    """An administrator signed in with his own password, then his account and his cookie."""
    user = User(username="bob", hashed_password=hash_password(ADMIN_PASSWORD), is_active=True, must_change_password=False)
    db_session.add(user)
    await db_session.commit()
    answer = await sign_in(client, "bob", ADMIN_PASSWORD)
    assert answer.status_code == 200, answer.text
    await _with_a_phone(db_session, user)
    return user, answer.cookies["rq_token"]


@pytest.mark.parametrize("role", ["admin", "moderator", "viewer"], ids=lambda role: f"now {role}")
async def test_a_name_taken_off_the_list_leaves_the_portal(client, db_session, bob, listed, role):
    """Whatever role is left on the account: nothing signs it in any more."""
    user, cookie = bob
    assert await _what_is_open(client, db_session, user, cookie) == OPEN
    profile = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    profile.role = role
    await db_session.commit()

    listed("admin")
    assert await _what_is_open(client, db_session, user, cookie) == CLOSED
    with media_server(httpx.Response(401)):  # where nobody is called Bob
        assert (await sign_in(client, "bob", ADMIN_PASSWORD)).status_code == 401


async def test_a_name_put_back_on_the_list_opens_the_portal_again(client, db_session, bob, listed):
    user, cookie = bob
    listed("admin")
    assert await _what_is_open(client, db_session, user, cookie) == CLOSED

    listed("admin", "bob")
    assert await _what_is_open(client, db_session, user, cookie) == OPEN
    assert (await sign_in(client, "bob", ADMIN_PASSWORD)).status_code == 200


async def test_a_name_taken_off_the_list_is_no_longer_counted_nor_told(db_session, bob, listed):
    """Who may answer a poll, and who has a request to settle: only those who can open the portal."""
    user_id = bob[0].id
    assert user_id in await portal_admins(db_session)
    before = (await open_accounts_by_role(db_session))["admin"]

    listed("admin")

    assert user_id not in await portal_admins(db_session)
    assert (await open_accounts_by_role(db_session))["admin"] == before - 1


async def test_a_member_made_administrator_was_never_on_the_list(client, db_session, listed):
    """The media server signs them in, before and after."""
    carol = await add_member(db_session, "carol", emby_id="emby-id-c", role="admin")
    await _with_a_phone(db_session, carol)
    with media_server(accepted("carol", "emby-id-c")):
        cookie = (await sign_in(client, "carol")).cookies["rq_token"]
    assert await _what_is_open(client, db_session, carol, cookie) == OPEN


@pytest.mark.parametrize("on_the_list", [True, False], ids=["listed", "not listed"])
@pytest.mark.parametrize(("source", "link", "role"), [
    # A member with neither password nor link is not here: signing in by name makes it another account.
    ("local", None, "admin"), ("local", "emby-id-a", "admin"), ("local", "emby-id-a", "viewer"),
    ("emby", "emby-id-a", "admin"), ("emby", "emby-id-a", "viewer"),
])
async def test_an_account_has_a_way_in_as_long_as_somebody_can_sign_in(client, db_session, listed, source, link, role, on_the_list):
    """Compared with the real sign-in, by its own password then by the media server."""
    user = await add_member(db_session, "member-a", emby_id=link, role=role, source=source)
    user.hashed_password = hash_password(ADMIN_PASSWORD)
    await db_session.commit()
    listed("admin", *["member-a"] * on_the_list)
    profile = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    expected = account_state.has_a_way_in(profile, "member-a")

    signed_in = (await sign_in(client, "member-a", ADMIN_PASSWORD)).status_code == 200
    with media_server(accepted("member-a", "emby-id-a")):
        signed_in = signed_in or (await sign_in(client, "member-a", "the one of Emby")).status_code == 200
    assert signed_in is expected
