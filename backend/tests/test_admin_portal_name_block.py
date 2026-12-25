"""An administrator whose name is blocked on the portal: the portal stays shut to them, by
their password as from the dashboard, and the dashboard stays open."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, select

from core.security import hash_password
from models.portal.account_sign_in import AccountSignIn
from models.portal.profile import UserProfile
from models.security import SecurityBlock
from models.user import User
from services.security import create_block, record_failure, release_block
from tests._session_tokens import session_token
from tests._signin_media_server_helpers import ADMIN_PASSWORD, sign_in

ENTER = "/api/portal/admin/requests/enter"
ADMIN_ME, PORTAL_ME = "/api/auth/me", "/api/portal/auth/me"
pytestmark = pytest.mark.asyncio


@pytest.fixture
async def alice(client, admin_user, db_session, monkeypatch) -> User:
    """The second administrator, signed in to the dashboard. She never opened the portal."""
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,alice")
    user = User(username="alice", hashed_password=hash_password(ADMIN_PASSWORD), is_active=True, must_change_password=False)
    db_session.add(user)
    await db_session.commit()
    client.cookies.set("mk_token", session_token("alice", "admin"))
    return user


async def _blocks(db, by: User, **more) -> int:
    asked = {"ip": None, "username": "alice", "scope": "portal", "permanent": True, **more}
    return await create_block(db, admin_id=by.id, **asked)


async def _enters(client) -> tuple[int, str | None]:
    answer = await client.post(ENTER)
    assert ("rq_token" in answer.cookies) is (answer.status_code == 200)
    return answer.status_code, answer.json().get("detail")


async def _opens(client, *urls: str) -> list[int]:
    return [(await client.get(url)).status_code for url in urls]


@pytest.mark.parametrize("known", ["never opened the portal", "never let in", "already there"])
async def test_the_dashboard_does_not_open_the_portal(client, admin_user, db_session, alice, known):
    if known == "never let in":
        db_session.add(UserProfile(user_id=alice.id, display_name="Alice", role="viewer", account_active=False))
        await db_session.commit()
    elif known == "already there":
        assert await _enters(client) == (200, None)
    block = await _blocks(db_session, admin_user)

    for _ in range(2):  # A page asks again.
        assert await _enters(client) == (401, "login_blocked")
    assert await _opens(client, ADMIN_ME, PORTAL_ME) == [200, 401]

    await release_block(db_session, block)
    # Who was signed out of it signs in again, as after any block of a name.
    assert await _enters(client) == ((401, "session_revoked") if known == "already there" else (200, None))


async def test_their_password_opens_the_dashboard_alone(client, admin_user, db_session, alice):
    client.cookies.delete("mk_token")
    assert (await sign_in(client, "alice", ADMIN_PASSWORD)).status_code == 200
    assert await _opens(client, ADMIN_ME, PORTAL_ME) == [200, 200]
    block = await _blocks(db_session, admin_user)

    answer = await sign_in(client, "alice", ADMIN_PASSWORD)

    assert (answer.status_code, answer.json()["scope"]) == (200, "admin")
    assert client.cookies.keys() & {"mk_token", "rq_token"} == {"mk_token"}
    assert await _opens(client, ADMIN_ME, PORTAL_ME) == [200, 401]
    assert await _enters(client) == (401, "login_blocked")

    await release_block(db_session, block)
    assert await _enters(client) == (200, None)
    assert await _opens(client, ADMIN_ME, PORTAL_ME) == [200, 200]


@pytest.mark.parametrize("written", ["alice-there", "Alice-There"], ids=["today", "by an older version"])
async def test_a_name_they_sign_in_with_is_theirs_too(client, admin_user, db_session, alice, written):
    """The one the media server knows them by. It signed them out: it keeps them out."""
    db_session.add(AccountSignIn(user_id=alice.id, name="alice-there", device="Test Browser", first_seen_at=datetime.now(UTC)))
    await db_session.commit()
    await _blocks(db_session, admin_user, username=written)
    assert await _enters(client) == (401, "login_blocked")


async def test_blocked_everywhere_under_that_name_they_keep_the_dashboard_alone(client, admin_user, db_session, alice):
    """Typed by the name of the account, their password still opens it."""
    db_session.add(AccountSignIn(user_id=alice.id, name="alice-there", device="Test Browser", first_seen_at=datetime.now(UTC)))
    await db_session.commit()
    await _blocks(db_session, admin_user, username="alice-there", scope="all")
    client.cookies.delete("mk_token")

    assert (await sign_in(client, "alice", ADMIN_PASSWORD)).status_code == 200

    assert client.cookies.keys() & {"mk_token", "rq_token"} == {"mk_token"}
    assert await _enters(client) == (401, "login_blocked")


async def test_the_names_of_others_cost_nothing(client, admin_user, db_session, alice):
    """Blocks have no end by default, they add up. Who owns a name is read from every account."""
    asked, engine = [], db_session.bind.sync_engine

    def note(_conn, _cursor, statement, *_):
        asked.append(statement)

    async def statements() -> int:
        asked.clear()
        assert await _enters(client) == (200, None)
        return len(asked)

    await _blocks(db_session, admin_user, username="robot")
    await _enters(client)  # The first one writes her profile.
    event.listen(engine, "before_cursor_execute", note)
    try:
        with_one = await statements()
        db_session.add_all(SecurityBlock(username=f"robot-{n}", scope="all", permanent=1, automatic=0) for n in range(30))
        await db_session.commit()
        with_many = await statements()
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert with_many == with_one


@pytest.mark.parametrize("block", [
    {"username": "bob"},
    {"scope": "admin_password"},
    {"permanent": False, "blocked_until": datetime(2026, 1, 1, tzinfo=UTC)},
], ids=["somebody else", "for something else", "over"])
async def test_no_other_block_shuts_it(client, admin_user, db_session, alice, block):
    await _blocks(db_session, admin_user, **block)
    assert await _enters(client) == (200, None)


async def test_a_block_with_an_end_holds_until_then(client, admin_user, db_session, alice):
    await _blocks(db_session, admin_user, permanent=False, blocked_until=datetime.now(UTC) + timedelta(minutes=5))
    assert await _enters(client) == (401, "login_blocked")


async def test_wrong_passwords_typed_by_anybody_shut_nothing(client, db_session, alice):
    """Three of them block the name by themselves: anybody could keep an administrator out."""
    for _ in range(3):
        await record_failure(db_session, "192.0.2.20", "alice", "portal")
    assert "alice" in list(await db_session.scalars(select(SecurityBlock.username)))

    assert await _enters(client) == (200, None)
    assert (await sign_in(client, "alice", ADMIN_PASSWORD)).status_code == 200
    assert await _opens(client, ADMIN_ME, PORTAL_ME) == [200, 200]


@pytest.mark.parametrize("scope", ["portal", "all"])
async def test_an_administrator_never_shuts_themselves_out(client, db_session, alice, scope):
    """Under a name of theirs on the media server, which the form does not know for theirs."""
    db_session.add(AccountSignIn(user_id=alice.id, name="alice-there", device="Test Browser", first_seen_at=datetime.now(UTC)))
    await db_session.commit()
    await _blocks(db_session, alice, username="alice-there", scope=scope)
    assert await _enters(client) == (200, None)
    assert await _opens(client, ADMIN_ME, PORTAL_ME) == [200, 200]
