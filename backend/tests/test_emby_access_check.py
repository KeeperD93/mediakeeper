"""The hourly look at the media server: the members it no longer lets in are signed out, and
nobody else, whatever it answers."""
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update

from core.security import hash_password
from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription
from models.user import User
from services.portal import emby_access_check
from services.portal.emby_access_check import check_emby_accounts
from services.scheduler import Scheduler
from tests._admin_emby_links_helpers import add_phone, phones_told, trail_of
from tests._session_tokens import session_token
from tests._signin_media_server_helpers import (
    ADMIN_PASSWORD,
    accepted,
    add_member,
    media_server,
    sign_in,
)

ME = "/api/portal/auth/me"
CLOSED = "user.emby_access_closed"
pytestmark = pytest.mark.asyncio


class FakeEmby:
    """A media server: who it knows, and what it answers instead when told to."""

    def __init__(self) -> None:
        self.address = "http://emby.test"
        self.users: dict[str, bool] = {}  # Its users, and whether each is blocked.
        self.locked_out: dict[str, int] = {}  # Since when, after wrong passwords.
        self.listing: httpx.Response | Exception | None = None
        self.one_user: httpx.Response | Exception | None = None
        self.asked: list[str] = []

    async def get(self, url: str, headers: dict) -> httpx.Response:
        path = url.removeprefix(self.address)
        self.asked.append(path)
        _, _, emby_user_id = path.removeprefix("/").partition("/")
        answer = self.one_user if emby_user_id else self.listing
        if isinstance(answer, Exception):
            raise answer
        if answer is not None:
            return answer
        if not emby_user_id:
            return httpx.Response(200, json=[self._told(each) for each in self.users])
        if emby_user_id not in self.users:
            return httpx.Response(404, text="Object not found")
        return httpx.Response(200, json=self._told(emby_user_id))

    def _told(self, emby_user_id: str) -> dict:
        policy = {"IsDisabled": self.users[emby_user_id], "LockedOutDate": self.locked_out.get(emby_user_id, 0)}
        return {"Id": emby_user_id, "Name": emby_user_id, "Policy": policy}


@pytest.fixture
def emby(monkeypatch) -> FakeEmby:
    server = FakeEmby()

    async def config(_db):
        return server.address, "key"

    async def source(_db):
        return {"source": "emby", "url": server.address, "api_key": "key"}

    monkeypatch.setattr("services.emby.users._get_emby_config", config)
    monkeypatch.setattr("services.emby.users.get_internal_client", lambda: server)
    monkeypatch.setattr(emby_access_check, "get_active_media_source", source)
    monkeypatch.setattr(emby_access_check, "_missing", ("", frozenset()))
    monkeypatch.setattr(emby_access_check, "_lockouts", {})
    return server


@pytest.fixture
async def members(db_session, emby) -> dict[str, User]:
    """Four members the media server knows, each signed in with a phone."""
    made = {}
    for name in ("alice", "bob", "carol", "dave"):
        made[name] = await _signed_in(db_session, name)
        emby.users[f"emby-{name}"] = False
    return made


async def _signed_in(db, name: str, **profile) -> User:
    user = await add_member(db, name, emby_id=f"emby-{name}", last_login_at=datetime.now(UTC) - timedelta(days=2), **profile)
    await add_phone(db, user)
    return user


async def _still_in(client, *names: str) -> list[str]:
    """Whose session, opened a while ago, still opens the portal."""
    left = []
    for name in names:
        client.cookies.clear()
        client.cookies.set("rq_token", session_token(name, "portal", iat=(datetime.now(UTC) - timedelta(days=1)).timestamp()))
        if (await client.get(ME)).status_code == 200:
            left.append(name)
    client.cookies.clear()
    return left


ALL = ("alice", "bob", "carol", "dave")


async def test_a_member_blocked_on_the_media_server_is_signed_out(client, db_session, emby, members):
    assert await check_emby_accounts(db_session) == {"checked": 4, "signed_out": 0}
    emby.users["emby-alice"] = True

    assert await check_emby_accounts(db_session) == {"checked": 4, "signed_out": 1}

    assert await _still_in(client, *ALL) == ["bob", "carol", "dave"]
    assert members["alice"].id not in await phones_told(db_session)
    assert await trail_of(db_session, members["alice"]) == [(CLOSED, {"reason": "blocked"}, None)]
    # The account itself is left as it is.
    kept = await db_session.scalar(select(UserProfile).where(UserProfile.user_id == members["alice"].id))
    assert (kept.account_active, kept.emby_user_id, members["alice"].is_active) == (True, "emby-alice", True)


async def test_whoever_was_signed_out_is_left_alone_until_they_come_back(client, db_session, emby, members):
    emby.users["emby-alice"] = True
    await check_emby_accounts(db_session)
    assert await check_emby_accounts(db_session) == {"checked": 3, "signed_out": 0}
    assert len(await trail_of(db_session, members["alice"])) == 1

    # Let in again there, they sign in, and stay.
    emby.users["emby-alice"] = False
    with media_server(accepted("alice", "emby-alice")):
        assert (await sign_in(client, "alice", "any")).status_code == 200
    assert await check_emby_accounts(db_session) == {"checked": 4, "signed_out": 0}
    assert (await client.get(ME)).status_code == 200
    # Blocked once more, they are signed out once more.
    emby.users["emby-alice"] = True
    assert (await check_emby_accounts(db_session))["signed_out"] == 1
    assert (await client.get(ME)).status_code == 401


async def test_a_member_removed_from_the_media_server_is_signed_out_at_the_second_check(client, db_session, emby, members):
    del emby.users["emby-alice"]

    assert (await check_emby_accounts(db_session))["signed_out"] == 0
    assert await _still_in(client, "alice") == ["alice"]
    assert (await check_emby_accounts(db_session))["signed_out"] == 1

    assert await _still_in(client, *ALL) == ["bob", "carol", "dave"]
    assert await trail_of(db_session, members["alice"]) == [(CLOSED, {"reason": "removed"}, None)]
    assert await check_emby_accounts(db_session) == {"checked": 3, "signed_out": 0}


# In doubt, nobody is signed out


def _set_up_again(emby: FakeEmby) -> None:
    """Everybody is there, under numbers of their own."""
    emby.users = {f"other-{name}": False for name in ALL}


def _half_of_them(emby: FakeEmby) -> None:
    emby.users = {"emby-dave": False}


def _nobody_left(emby: FakeEmby) -> None:
    emby.users = {}


def _down(emby: FakeEmby) -> None:
    emby.listing = httpx.ConnectError("refused")


def _key_refused(emby: FakeEmby) -> None:
    emby.listing = httpx.Response(401)


def _page_of_a_proxy(emby: FakeEmby) -> None:
    emby.listing = httpx.Response(200, text="<html>")


def _something_else(emby: FakeEmby) -> None:
    emby.listing = httpx.Response(200, json={"Items": []})


@pytest.mark.parametrize("answers", [
    _set_up_again, _half_of_them, _nobody_left, _down, _key_refused, _page_of_a_proxy, _something_else,
])
async def test_a_media_server_that_no_longer_knows_them_signs_nobody_out(client, db_session, emby, members, answers):
    answers(emby)
    for _ in range(3):
        assert (await check_emby_accounts(db_session))["signed_out"] == 0
    assert await _still_in(client, *ALL) == list(ALL)
    assert (await db_session.scalars(select(AdminAuditLog))).all() == []
    assert len((await db_session.scalars(select(PushSubscription))).all()) == 4


@pytest.mark.parametrize("answer", [
    httpx.Response(200, json={"Id": "emby-alice"}), httpx.Response(400), httpx.Response(401), httpx.Response(500),
    httpx.Response(204), httpx.ReadTimeout("slow"),
], ids=["there after all", "400", "401", "500", "204", "no answer"])
async def test_only_a_server_that_says_it_does_not_know_them_counts(client, db_session, emby, members, answer):
    """Left out of the list for a reason of its own: only a 404 on their number says they are gone."""
    del emby.users["emby-alice"]
    emby.one_user = answer
    for _ in range(3):
        assert (await check_emby_accounts(db_session))["signed_out"] == 0
    assert await _still_in(client, "alice") == ["alice"]


@pytest.fixture
def a_while_later(monkeypatch):
    """Move the clock, by an hour unless told otherwise."""
    clock = {"now": 1000.0}
    monkeypatch.setattr(emby_access_check, "monotonic", lambda: clock["now"])
    return lambda seconds=3600: clock.update(now=clock["now"] + seconds)


async def test_a_lockout_after_wrong_passwords_signs_nobody_out(client, db_session, emby, members, a_while_later):
    """The media server may then say its user is blocked, for a moment, and at every check."""
    emby.users["emby-alice"] = True
    for since in (111, 222, 333):
        emby.locked_out["emby-alice"] = since
        assert (await check_emby_accounts(db_session))["signed_out"] == 0
        a_while_later()
    # Over, then locked out once more at the same date as the last one known: it starts anew.
    emby.users["emby-alice"] = False
    assert (await check_emby_accounts(db_session))["signed_out"] == 0
    a_while_later()
    emby.users["emby-alice"] = True
    assert (await check_emby_accounts(db_session))["signed_out"] == 0
    assert await _still_in(client, "alice") == ["alice"]


async def test_a_member_blocked_there_is_signed_out_whatever_lockout_came_before(client, db_session, emby, members, a_while_later):
    emby.users["emby-alice"], emby.locked_out["emby-alice"] = True, 111
    # Again right after, as an administrator may run it by hand.
    assert (await check_emby_accounts(db_session))["signed_out"] == 0
    a_while_later(60)
    assert (await check_emby_accounts(db_session))["signed_out"] == 0
    a_while_later()
    assert (await check_emby_accounts(db_session))["signed_out"] == 1
    assert await _still_in(client, *ALL) == ["bob", "carol", "dave"]


@pytest.mark.parametrize("between", ["a failure", "another address", "back for a while"])
async def test_the_two_checks_have_to_follow_each_other(client, db_session, emby, members, between):
    del emby.users["emby-alice"]
    await check_emby_accounts(db_session)

    if between == "a failure":
        emby.listing = httpx.Response(503)
        await check_emby_accounts(db_session)
        emby.listing = None
    elif between == "another address":
        emby.address = "http://emby-two.test"
    else:
        emby.users["emby-alice"] = False
        await check_emby_accounts(db_session)
        del emby.users["emby-alice"]

    assert (await check_emby_accounts(db_session))["signed_out"] == 0
    assert (await check_emby_accounts(db_session))["signed_out"] == 1


async def test_the_only_member_linked_is_never_taken_for_removed(client, db_session, emby):
    """Nothing tells their absence from a media server set up again."""
    await _signed_in(db_session, "alice")
    emby.users = {"somebody-else": False}
    for _ in range(3):
        assert (await check_emby_accounts(db_session))["signed_out"] == 0
    assert await _still_in(client, "alice") == ["alice"]


# Who is concerned


async def test_an_administrator_with_their_own_password_is_not_concerned(client, db_session, emby, members, admin_user):
    db_session.add(UserProfile(
        user_id=admin_user.id, display_name="Admin", role="admin", source="emby", emby_user_id="emby-admin",
        account_active=True, last_login_at=datetime.now(UTC),
    ))
    await db_session.commit()
    emby.users["emby-admin"] = True

    assert await check_emby_accounts(db_session) == {"checked": 4, "signed_out": 0}

    assert (await sign_in(client, "admin", ADMIN_PASSWORD)).status_code == 200
    # Without one, theirs is the media server's.
    await db_session.execute(update(User).where(User.id == admin_user.id).values(hashed_password=hash_password("__emby_auth__")))
    await db_session.commit()
    db_session.expire_all()
    assert (await check_emby_accounts(db_session))["signed_out"] == 1


async def test_an_account_nobody_opened_yet_gets_no_date(db_session, emby, members):
    """Dated, the sign-in page would tell its password is right."""
    never = await add_member(db_session, "erin", emby_id="emby-erin", account_active=False)
    quiet = await add_member(db_session, "frank", emby_id="emby-frank")
    emby.users |= {"emby-erin": True, "emby-frank": True}

    assert await check_emby_accounts(db_session) == {"checked": 4, "signed_out": 0}

    dates = select(UserProfile.tokens_invalidated_at).where(UserProfile.user_id.in_([never.id, quiet.id]))
    assert (await db_session.scalars(dates)).all() == [None, None]


async def test_a_link_given_to_somebody_else_meanwhile_signs_nobody_out(client, db_session, emby, members, monkeypatch):
    """The answer was about the Emby user, no longer theirs by now."""
    emby.users["emby-alice"] = True
    real = emby_access_check.list_emby_users

    async def changed_meanwhile(db):
        listed = await real(db)
        await db.execute(
            update(UserProfile).where(UserProfile.user_id == members["alice"].id).values(emby_user_id="emby-new")
            .execution_options(synchronize_session=False)
        )
        await db.commit()
        return listed

    monkeypatch.setattr(emby_access_check, "list_emby_users", changed_meanwhile)
    assert (await check_emby_accounts(db_session))["signed_out"] == 0
    assert await _still_in(client, "alice") == ["alice"]


async def test_one_that_fails_does_not_keep_the_others_signed_in(client, db_session, emby, members, monkeypatch, caplog):
    emby.users |= {"emby-alice": True, "emby-bob": True}
    real, alice_id = emby_access_check.revoke_sessions, members["alice"].id

    async def fails_for_alice(db, user):
        if user.id == alice_id:
            raise RuntimeError("database is locked")
        return await real(db, user)

    monkeypatch.setattr(emby_access_check, "revoke_sessions", fails_for_alice)
    assert (await check_emby_accounts(db_session))["signed_out"] == 1
    assert f"user_id={alice_id} not signed out" in caplog.text
    monkeypatch.setattr(emby_access_check, "revoke_sessions", real)
    assert await _still_in(client, *ALL) == ["alice", "carol", "dave"]
    # The next check makes up for it.
    assert (await check_emby_accounts(db_session))["signed_out"] == 1


async def test_the_check_never_waits_behind_a_long_scan():
    assert "emby_accounts_check" in Scheduler._LIGHTWEIGHT_TASKS


async def test_a_check_asks_little_of_the_media_server(db_session, emby, members):
    await check_emby_accounts(db_session)
    assert len(emby.asked) == 1
    emby.asked.clear()
    del emby.users["emby-alice"]
    await check_emby_accounts(db_session)
    assert len(emby.asked) == 2
