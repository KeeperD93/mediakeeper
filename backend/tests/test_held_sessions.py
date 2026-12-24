"""What the administrator decides reaches the sessions already open: a blocked name or address,
the end of an access, the maintenance of the portal."""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

import main
from models.portal.account_sign_in import AccountSignIn
from models.portal.profile import UserProfile
from models.security import SecurityBlock
from models.settings import Setting
from models.user import User
from services import session_gate
from services.portal.admin_users_actions import set_account_active
from services.portal.admin_users_security import force_logout
from services.portal.maintenance import update_maintenance_settings
from services.security import create_block, record_failure, release_block
from tests._chat_ws_helpers import update_profile
from tests._session_tokens import session_token
from tests._signin_media_server_helpers import (
    accepted,
    add_member,
    media_server,
    sign_in,
)
from tests.test_notification_locks import ACCOUNT, locks_taken

ADMIN_ME, PORTAL_ME, PAGE, PICTURE = (
    "/api/auth/me", "/api/portal/auth/me", "/api/portal/notifications", "/api/emby/image/1",
)
# As the tests call: no proxy in front, and no address of their own.
HERE, ELSEWHERE = "127.0.0.1", "192.0.2.20"
pytestmark = pytest.mark.asyncio


@pytest.fixture
async def device(client, monkeypatch):
    """A device signed in on one side, at an address of its own."""
    opened = []

    async def sign(name: str, scope: str = "portal", *, address: str = HERE) -> AsyncClient:
        http = AsyncClient(
            transport=ASGITransport(app=main.app, client=(address, 1)), base_url="http://test",
            cookies={{"admin": "mk_token", "portal": "rq_token"}[scope]: session_token(name, scope)},
        )
        opened.append(http)
        return http

    monkeypatch.setattr("api.core_routes.proxy_image", AsyncMock(return_value=(b"img", "image/jpeg")))
    yield sign
    for http in opened:
        await http.aclose()


async def _codes(http: AsyncClient, *urls: str) -> list[int]:
    return [(await http.get(url)).status_code for url in urls]


async def _blocks(db, **more) -> int:
    asked = {"admin_id": None, "ip": None, "username": None, "scope": "all", "permanent": True, **more}
    return await create_block(db, **asked)


# A name


async def test_blocking_a_name_signs_its_owner_out(client, db_session, device):
    await add_member(db_session, "alice", emby_id="emby-alice")
    await add_member(db_session, "bob")
    alice, bob = await device("alice"), await device("bob")
    assert await _codes(alice, PORTAL_ME, PAGE) == [200, 200]

    block = await _blocks(db_session, username="alice")

    assert await _codes(alice, PORTAL_ME, PAGE, PICTURE) == [401, 401, 401]
    assert await _codes(bob, PORTAL_ME, PAGE, PICTURE) == [200, 200, 200]
    # Lifted, they sign in again.
    await release_block(db_session, block)
    assert await _codes(alice, PORTAL_ME) == [401]
    with media_server(accepted("alice", "emby-alice")):
        assert (await sign_in(client, "alice", "any")).status_code == 200


async def test_the_name_somebody_signs_in_with_is_theirs_too(db_session, device):
    """The media server may know them by another one than their account."""
    member = await add_member(db_session, "alice")
    db_session.add(AccountSignIn(user_id=member.id, name="alice-there", device="Test Browser", first_seen_at=datetime.now(UTC)))
    await db_session.commit()
    alice = await device("alice")

    await _blocks(db_session, username="alice-there")

    assert await _codes(alice, PORTAL_ME) == [401]


@pytest.mark.parametrize(("scope", "left"), [("admin", ["portal"]), ("portal", ["admin"]), ("all", []), ("admin_password", ["admin", "portal"])])
async def test_a_name_is_signed_out_of_the_side_it_is_blocked_on(db_session, admin_user, device, monkeypatch, scope, left):
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,alice")
    await add_member(db_session, "alice", role="admin")
    sides = {side: await device("alice", side) for side in ("admin", "portal")}

    await _blocks(db_session, username="alice", scope=scope, admin_id=admin_user.id)

    answers = {"admin": await _codes(sides["admin"], ADMIN_ME), "portal": await _codes(sides["portal"], PORTAL_ME)}
    assert [side for side, codes in answers.items() if codes == [200]] == left


async def test_the_accounts_of_a_name_are_held_in_the_order_of_every_writer(db_session):
    """In another order, a change of links and this block would each wait for the other."""
    for name in ("alice", "bob"):
        member = await add_member(db_session, name)
        db_session.add(AccountSignIn(user_id=member.id, name="shared", device="Test Browser", first_seen_at=datetime.now(UTC)))
    await db_session.commit()
    with locks_taken(db_session) as locked:
        await _blocks(db_session, username="shared")
    assert (locked[0], locked.count(ACCOUNT)) == ("user_profiles, its key shared", 2)


async def test_an_administrator_never_signs_themselves_out(db_session, admin_user, device):
    """Under a name of theirs on the media server, which the form does not know for theirs."""
    db_session.add(AccountSignIn(user_id=admin_user.id, name="admin-there", device="Test Browser", first_seen_at=datetime.now(UTC)))
    await db_session.commit()
    admin = await device("admin", "admin")
    await _blocks(db_session, username="admin-there", admin_id=admin_user.id)
    assert await _codes(admin, ADMIN_ME) == [200]


# An account never activated


async def _force_logout(db, user_id: int) -> None:
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    assert (await force_logout(db, profile, await db.get(User, user_id), admin_user_id=None))["ok"]


@pytest.mark.parametrize("act", ["name blocked then freed", "force logout"])
async def test_signing_out_an_account_never_activated_leaves_it_so(client, db_session, act):
    """The sign-in page goes on answering as to a wrong password."""
    bob = await add_member(db_session, "bob", emby_id="emby-bob", account_active=False)

    if act == "force logout":
        await _force_logout(db_session, bob.id)
    else:
        await release_block(db_session, await _blocks(db_session, username="bob"))

    with media_server(accepted("bob", "emby-bob")):
        told = await sign_in(client, "bob", "any")
    assert (told.status_code, told.json()["detail"]) == (401, "invalid_credentials")


async def test_an_account_never_activated_still_leaves_the_backoffice(db_session, admin_user, device, monkeypatch):
    """Who administers may never have opened the portal."""
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,bob")
    await add_member(db_session, "bob", account_active=False)
    bob = await device("bob", "admin")
    assert await _codes(bob, ADMIN_ME) == [200]

    await _blocks(db_session, username="bob", admin_id=admin_user.id)

    assert await _codes(bob, ADMIN_ME) == [401]


async def test_an_account_activated_meanwhile_is_signed_out(db_session, device):
    """What this request read of it first is not what it finds once it holds it."""
    bob = await add_member(db_session, "bob", active=False, account_active=False)
    seen = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == bob.id))
    async with AsyncSession(db_session.bind, expire_on_commit=False) as other:
        theirs = await other.scalar(select(UserProfile).where(UserProfile.user_id == bob.id))
        await set_account_active(other, theirs, await other.get(User, bob.id), active=True, admin_user_id=None)
    phone = await device("bob")
    assert (await _codes(phone, PORTAL_ME), seen.account_active) == ([200], False)

    await _force_logout(db_session, bob.id)

    assert await _codes(phone, PORTAL_ME) == [401]


# An address


@pytest.mark.parametrize(("scope", "portal", "admin"), [("all", 401, 401), ("portal", 401, 200), ("admin", 200, 401)])
async def test_a_blocked_address_is_held_back_and_no_other(db_session, admin_user, device, scope, portal, admin):
    await add_member(db_session, "alice")
    here, away = await device("alice"), await device("alice", address=ELSEWHERE)
    office = await device("admin", "admin")
    assert await _codes(here, PORTAL_ME) == [200]

    block = await _blocks(db_session, ip=HERE, scope=scope)

    assert await _codes(here, PORTAL_ME, PAGE, PICTURE) == [portal] * 3
    assert await _codes(office, ADMIN_ME, PICTURE) == [admin] * 2
    assert await _codes(away, PORTAL_ME, PAGE, PICTURE) == [200] * 3
    # Lifted, the same session goes on.
    await release_block(db_session, block)
    assert await _codes(here, PORTAL_ME, PAGE) == [200, 200]


async def test_the_block_of_an_address_ends_when_it_says(db_session, device, monkeypatch):
    await add_member(db_session, "alice")
    alice = await device("alice")
    end = datetime.now(UTC) + timedelta(minutes=10)
    await _blocks(db_session, ip=HERE, permanent=False, blocked_until=end)
    assert await _codes(alice, PORTAL_ME) == [401]

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return end + timedelta(seconds=1)

    monkeypatch.setattr(session_gate, "datetime", Later)  # Still in memory.
    assert await _codes(alice, PORTAL_ME) == [200]


async def test_wrong_passwords_sign_nobody_out(db_session, device):
    """Three of them block a name and an address by themselves: a sign-in waits, nothing more."""
    await add_member(db_session, "alice")
    alice = await device("alice")
    for _ in range(3):
        await record_failure(db_session, HERE, "alice", "portal")
    assert len((await db_session.scalars(select(SecurityBlock))).all()) == 2
    session_gate.forget_gate()
    assert await _codes(alice, PORTAL_ME, PAGE) == [200, 200]


# The end of an access


async def test_an_access_that_ended_opens_nothing_whatever_the_timer_does(client, db_session, device):
    """The task that switches the account off may be paused, or late."""
    end = datetime.now(UTC) + timedelta(days=1)
    member = await add_member(db_session, "alice", emby_id="emby-alice", access_end_date=end)
    alice = await device("alice")
    assert await _codes(alice, PORTAL_ME, PAGE, PICTURE) == [200] * 3

    await update_profile(db_session, member.id, access_end_date=datetime.now(UTC) - timedelta(seconds=1))

    assert await _codes(alice, PORTAL_ME, PAGE, PICTURE) == [401] * 3
    with media_server(accepted("alice", "emby-alice")), \
         patch("services.portal.admin_users_expiration.set_emby_user_enabled", new=AsyncMock(return_value={"ok": True})):
        told = await sign_in(client, "alice", "any")
    assert (told.status_code, told.json()["detail"]) == (403, "account_disabled")


# The portal of an administrator


@pytest.mark.parametrize("held_back", ["address", "name", "end of access"])
async def test_an_administrator_is_told_when_the_portal_is_not_open_to_them(
    db_session, admin_user, device, monkeypatch, held_back,
):
    """Their session of the backoffice opens the portal by itself: handed one that opens
    nothing, the page would go back and forth between the portal and the sign-in."""
    monkeypatch.setenv("MK_ADMIN_USERS", "admin,alice")
    member = await add_member(db_session, "alice", role="admin")
    alice = await device("alice", "admin")
    csrf = {"X-CSRF-Token": "pytest-csrf-token-padded-to-pass-allowlist"}
    alice.cookies.set("mk_csrf", csrf["X-CSRF-Token"])
    enter = "/api/portal/admin/requests/enter"
    assert "rq_token" in (await alice.post(enter, headers=csrf)).cookies

    if held_back == "address":
        await _blocks(db_session, ip=HERE, scope="portal")
    elif held_back == "name":
        await _blocks(db_session, username="alice", scope="portal", admin_id=admin_user.id)
    else:
        await update_profile(db_session, member.id, access_end_date=datetime.now(UTC) - timedelta(seconds=1))

    refused = await alice.post(enter, headers=csrf)
    assert (refused.status_code, dict(refused.cookies)) == (401, {})
    assert await _codes(alice, ADMIN_ME) == [200]


async def test_the_state_of_the_maintenance_is_the_one_members_meet(db_session, device):
    """Said open while their calls are refused, the page would go back and forth too."""
    await add_member(db_session, "alice")
    alice = await device("alice")
    assert await _codes(alice, PAGE) == [200]
    db_session.add(Setting(key="maintenance.enabled", value="true"))  # As a restored backup does.
    await db_session.commit()
    for _ in range(2):
        said, met = await alice.get("/api/portal/maintenance"), await alice.get(PAGE)
        assert said.json()["enabled"] is (met.status_code == 403)
        session_gate.forget_gate()


# The maintenance


async def test_the_maintenance_closes_the_portal_to_members_at_once(db_session, admin_user, device):
    await add_member(db_session, "alice")
    await add_member(db_session, "carol", role="admin")
    alice, carol, office = await device("alice"), await device("carol"), await device("admin", "admin")
    assert await _codes(alice, PAGE) == [200]

    await update_maintenance_settings(db_session, enabled=True)

    held = await alice.get(PAGE)
    assert (held.status_code, held.json()["detail"]) == (403, "maintenance")
    assert await _codes(alice, PICTURE) == [401]
    # Who works on it goes on.
    assert await _codes(carol, PORTAL_ME, PAGE, PICTURE) == [200] * 3
    assert await _codes(office, ADMIN_ME) == [200]
    # The waiting page: whose account it is, and a name to choose again.
    waiting = [PORTAL_ME, "/api/portal/profiles/me/username-state", "/api/portal/profiles/me/check-username?name=Alicia"]
    assert await _codes(alice, *waiting) == [200] * 3
    proof = {"X-CSRF-Token": alice.cookies["mk_csrf"]}
    chosen = await alice.put("/api/portal/profiles/me", json={"display_name": "Alicia"}, headers=proof)
    assert chosen.status_code == 200, chosen.text

    await update_maintenance_settings(db_session, enabled=False)
    assert await _codes(alice, PAGE, PICTURE) == [200, 200]


# What it costs


async def test_the_checks_add_no_query_to_a_call(db_session, admin_user, device):
    await add_member(db_session, "alice")
    alice, office = await device("alice"), await device("admin", "admin")
    asked = []
    engine = db_session.bind.sync_engine

    def note(_conn, _cursor, statement, *_):
        asked.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    try:
        counts = []
        for http, url in ((alice, PICTURE), (office, PICTURE)):
            for _ in range(2):
                asked.clear()
                assert (await http.get(url)).status_code == 200
                counts.append(len(asked))
    finally:
        event.remove(engine, "before_cursor_execute", note)
    # The first call of all reads the blocks and the maintenance; the others, the account alone.
    assert counts == [3, 1, 1, 1]


async def test_what_changes_during_a_read_is_not_covered_by_it(db_session, monkeypatch):
    """The read began before the block: kept, it would hide it for half a minute."""
    real = session_gate._read

    async def blocked_meanwhile(db):
        before = await real(db)
        monkeypatch.setattr(session_gate, "_read", real)
        await _blocks(db_session, ip=ELSEWHERE)
        return before

    monkeypatch.setattr(session_gate, "_read", blocked_meanwhile)
    assert await session_gate.is_address_blocked(db_session, ELSEWHERE, "portal") is False
    assert await session_gate.is_address_blocked(db_session, ELSEWHERE, "portal") is True


async def test_a_change_made_elsewhere_is_seen_within_half_a_minute(db_session, monkeypatch):
    """By a restored backup, or straight in the database."""
    assert await session_gate.is_address_blocked(db_session, ELSEWHERE, "portal") is False
    db_session.add(SecurityBlock(ip=ELSEWHERE, scope="portal", permanent=1))
    await db_session.commit()
    assert await session_gate.is_address_blocked(db_session, ELSEWHERE, "portal") is False
    real = session_gate.time.monotonic
    monkeypatch.setattr(session_gate.time, "monotonic", lambda: real() + 31)
    assert await session_gate.is_address_blocked(db_session, ELSEWHERE, "portal") is True
