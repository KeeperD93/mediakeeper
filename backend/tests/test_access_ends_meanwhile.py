"""An access ends while its administrator, its member and the hourly task all touch it.

The media server here keeps its own state: what is read at the end is what is really open there.
"""
import asyncio
from collections.abc import Awaitable, Callable
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from models.portal.audit import AdminAuditLog
from models.portal.profile import UserProfile
from models.user import User
from services.emby import users as emby_users
from services.portal import admin_users_expiration
from services.portal.admin_users_actions import (
    extend_access,
    set_access_window,
    set_emby_account,
)
from services.portal.admin_users_expiration import (
    expire_due_users,
    expire_profile_if_due,
)

URL = "http://emby.test"


class Emby:
    """``during``: called each time it has closed or opened somebody, with who and whether it closed them."""

    def __init__(self, **closed: bool) -> None:
        self.users: dict = {name: {"Id": name, "Policy": {"IsDisabled": is_closed}} for name, is_closed in closed.items()}
        self.sessions: object = []
        self.signed_out: list[str] = []
        self.during: Callable[[str, bool], Awaitable[None]] | None = None

    def is_closed(self, name: str) -> bool:
        return self.users[name]["Policy"]["IsDisabled"]

    async def get(self, url: str, **_request) -> SimpleNamespace:
        what = url.removeprefix(f"{URL}/")
        body = self.sessions if what == "Sessions" else self.users[what.split("/")[1]]
        return SimpleNamespace(status_code=200, json=lambda: deepcopy(body))

    async def post(self, url: str, json: dict | None = None, **_request) -> SimpleNamespace:
        _, name, what = url.removeprefix(f"{URL}/").split("/")
        if what == "Logout":
            self.signed_out.append(name)
        else:
            self.users[name] = {"Id": name, "Policy": json}
            if self.during:
                await self.during(name, json["IsDisabled"])
        return SimpleNamespace(status_code=204, text="")


@pytest.fixture
def emby(monkeypatch) -> Callable[..., Emby]:
    async def config(_db):
        return URL, "k"

    def serve(**closed: bool) -> Emby:
        server = Emby(**closed)
        monkeypatch.setattr(emby_users, "get_internal_client", lambda: server)
        monkeypatch.setattr(emby_users, "_get_emby_config", config)
        return server

    return serve


@pytest.fixture
def sessions(db_session):
    return async_sessionmaker(db_session.bind, expire_on_commit=False)


async def _member(sessions, name: str = "alice", **more) -> int:
    async with sessions() as db:
        user = User(username=name, hashed_password="unused", is_active=True)
        db.add(user)
        await db.flush()
        db.add(UserProfile(**{
            "user_id": user.id, "display_name": name, "role": "viewer", "account_active": True, "emby_user_id": name,
            "access_end_date": datetime.now(UTC) - timedelta(hours=1), **more,
        }))
        await db.commit()
        return user.id


async def _of(db, user_id: int) -> tuple[UserProfile, User]:
    return await db.scalar(select(UserProfile).where(UserProfile.user_id == user_id)), await db.get(User, user_id)


async def _signs_in(sessions, user_id: int) -> bool:
    """Whether the sign-in is told that the access is over."""
    async with sessions() as db:
        return await expire_profile_if_due(db, *await _of(db, user_id))


async def _hourly_task(sessions, _user_id: int | None = None) -> dict:
    async with sessions() as db:
        return await expire_due_users(db)


async def _extend(sessions, user_id: int) -> None:
    async with sessions() as db:
        await extend_access(db, (await _of(db, user_id))[0], months=1, admin_user_id=None)


async def _switch(sessions, user_id: int, *each: bool) -> None:
    """An administrator opens (True) or closes (False) them on the media server, one after the other."""
    for enabled in each:
        async with sessions() as db:
            await set_emby_account(db, (await _of(db, user_id))[0], enabled=enabled, admin_user_id=None)


async def _remove_the_end(sessions, user_id: int) -> None:
    async with sessions() as db:
        await set_access_window(db, (await _of(db, user_id))[0], start=None, end=None, admin_user_id=None)


async def _state(sessions, user_id: int) -> tuple[bool, bool]:
    """Open here, and closed on the media server as far as the screen says."""
    async with sessions() as db:
        profile, user = await _of(db, user_id)
        return bool(profile.account_active and user.is_active), bool(profile.emby_is_disabled)


@pytest.mark.parametrize("closes", [_signs_in, _hourly_task])
@pytest.mark.parametrize("change", [_extend, _remove_the_end])
async def test_an_access_extended_as_it_closes_stays_open_everywhere(sessions, emby, closes, change):
    alice, server = await _member(sessions), emby(alice=False)

    async def the_administrator_acts(_name, closed):
        if closed:
            await change(sessions, alice)

    server.during = the_administrator_acts
    await closes(sessions, alice)

    assert await _state(sessions, alice) == (True, False)
    assert server.is_closed("alice") is False


async def test_an_access_ends_on_the_media_server_whatever_the_screen_says(sessions, emby):
    """Closed there once, and opened again there by hand: nothing here knows of it."""
    alice, server = await _member(sessions, emby_is_disabled=True), emby(alice=False)

    assert (await _hourly_task(sessions))["emby_disabled"] == 1

    assert (server.is_closed("alice"), await _state(sessions, alice)) == (True, (False, True))
    assert (await _hourly_task(sessions))["processed"] == 0


async def test_extended_as_it_closes_it_opens_again_whatever_the_screen_said(sessions, emby):
    alice, server = await _member(sessions, emby_is_disabled=True), emby(alice=False)

    async def the_administrator_extends(_name, closed):
        if closed:
            await _extend(sessions, alice)

    server.during = the_administrator_extends
    await _hourly_task(sessions)

    assert (server.is_closed("alice"), await _state(sessions, alice)) == (False, (True, False))


@pytest.mark.parametrize("extended_first", [True, False])
@pytest.mark.parametrize("said", [None, False, True])
async def test_the_hourly_check_that_sees_the_closing_does_not_keep_it(sessions, emby, monkeypatch, said, extended_first):
    """Both tasks start together: the check writes what this very closing did."""
    alice, server = await _member(sessions, emby_is_disabled=said), emby(alice=False)

    async def seen_by_the_check():
        async with sessions() as db:
            (await _of(db, alice))[0].emby_is_disabled = True
            await db.commit()

    async def meanwhile(_name, closed):
        if closed:
            first, then = (_extend(sessions, alice), seen_by_the_check()) if extended_first else (seen_by_the_check(), _extend(sessions, alice))
            await first
            await then

    server.during = meanwhile
    await _hourly_task(sessions)

    assert (server.is_closed("alice"), await _state(sessions, alice)) == (False, (True, False))


async def test_whoever_only_uses_the_media_server_is_opened_again_there(sessions, emby):
    """Their account here was closed long ago, and stays so."""
    alice, server = await _member(sessions, account_active=False), emby(alice=False)
    server.during = lambda _name, closed: _extend(sessions, alice) if closed else asyncio.sleep(0)

    await _hourly_task(sessions)

    assert (server.is_closed("alice"), await _state(sessions, alice)) == (False, (False, False))


@pytest.mark.parametrize("closed_there, said", [(False, (False, True)), (True, (True,))])
async def test_an_administrator_who_opens_them_again_has_the_last_word(sessions, emby, closed_there, said):
    """Said after this call has read the account, and before it closes it."""
    alice, server = await _member(sessions, emby_is_disabled=closed_there), emby(alice=closed_there)
    read = server.get

    async def then_the_administrator(url, **request):
        answer, server.get = await read(url, **request), read
        await _extend(sessions, alice)
        await _switch(sessions, alice, *said)
        return answer

    server.get = then_the_administrator
    await _hourly_task(sessions)

    assert (server.is_closed("alice"), await _state(sessions, alice)) == (False, (True, False))


@pytest.mark.parametrize("closed", ["alice, long before", "bob, meanwhile"])
async def test_only_what_was_said_of_them_since_counts(sessions, emby, closed):
    alice, server = await _member(sessions), emby(alice=False, bob=False)
    bob = await _member(sessions, "bob", access_end_date=None)
    if closed == "alice, long before":
        await _switch(sessions, alice, False)
        server.users["alice"]["Policy"]["IsDisabled"] = False  # opened again on the media server itself

    async def extended(name, _closed):
        if name == "alice":
            server.during = None
            await _extend(sessions, alice)
            if closed == "bob, meanwhile":
                await _switch(sessions, bob, False)

    server.during = extended
    await _hourly_task(sessions)

    assert (server.is_closed("alice"), await _state(sessions, alice)) == (False, (True, False))


async def test_nothing_is_opened_again_where_nothing_was_closed(sessions, emby):
    """The media server refuses the closing: the account is left as it is there."""
    alice, server = await _member(sessions), emby(alice=False)
    asked, answer = [], server.post

    async def refused(url, json=None, **request):
        asked.append(json)
        await _extend(sessions, alice)
        return SimpleNamespace(status_code=500, text="") if len(asked) == 1 else await answer(url, json=json, **request)

    server.post = refused
    await _hourly_task(sessions)

    assert ([one["IsDisabled"] for one in asked], await _state(sessions, alice)) == ([True], (True, False))


async def test_the_end_of_an_access_makes_one_line_however_many_close_it(sessions, emby):
    alice, server = await _member(sessions, emby_is_disabled=True), emby(alice=False)

    async def another_pass(_name, _closed):
        server.during = None
        await _hourly_task(sessions)

    server.during = another_pass
    await _signs_in(sessions, alice)

    async with sessions() as db:
        lines = await db.scalar(select(func.count()).where(AdminAuditLog.action == "user.access_expired"))
    assert (server.is_closed("alice"), lines) == (True, 1)


async def test_a_server_that_could_not_be_asked_is_asked_again(sessions, emby):
    alice, server = await _member(sessions, emby_is_disabled=True), emby(alice=False)
    known, server.users["alice"] = server.users["alice"], "busy"
    await _hourly_task(sessions)
    assert await _state(sessions, alice) == (False, False)

    server.users["alice"] = known
    await _hourly_task(sessions)

    assert (server.is_closed("alice"), await _state(sessions, alice)) == (True, (False, True))


async def test_a_test_instance_changes_neither_the_server_nor_what_it_knew(sessions, emby, monkeypatch):
    monkeypatch.setattr(admin_users_expiration, "may_reach_outside", lambda: False)
    alice, server = await _member(sessions, emby_is_disabled=True), emby(alice=False)

    await _hourly_task(sessions)

    assert (server.is_closed("alice"), await _state(sessions, alice)) == (False, (False, True))


async def test_whom_an_administrator_closed_on_the_media_server_stays_closed(sessions, emby):
    """By hand, there: nothing here knows of it."""
    alice, server = await _member(sessions), emby(alice=True)
    server.during = lambda *_: _extend(sessions, alice)

    await _hourly_task(sessions)

    assert server.is_closed("alice") is True


async def test_whom_an_administrator_closes_meanwhile_stays_closed(sessions, emby):
    alice, server = await _member(sessions), emby(alice=False)

    async def extended_then_closed(_name, _closed):
        server.during = None
        await _extend(sessions, alice)
        await _switch(sessions, alice, False)

    server.during = extended_then_closed
    await _hourly_task(sessions)

    assert await _state(sessions, alice) == (True, True)
    assert server.is_closed("alice") is True


async def test_an_access_the_task_closed_first_is_not_opened_again_by_halves(sessions, emby):
    """A sign-in waits for the media server, the task closes the access, then it is extended."""
    alice, server = await _member(sessions), emby(alice=False)

    async def closed_then_extended(_name, _closed):
        server.during = None
        await _hourly_task(sessions)
        await _extend(sessions, alice)

    server.during = closed_then_extended
    await _signs_in(sessions, alice)

    assert (await _state(sessions, alice))[1] is server.is_closed("alice") is True


async def test_a_server_stopped_before_it_opened_again_leaves_the_screen_right(sessions, emby):
    alice, server = await _member(sessions), emby(alice=False)
    post = server.post

    async def stopped(url, json=None, **request):
        if json and not json["IsDisabled"]:
            raise asyncio.CancelledError
        return await post(url, json=json, **request)

    server.post, server.during = stopped, lambda *_: _extend(sessions, alice)
    with pytest.raises(asyncio.CancelledError):
        await _hourly_task(sessions)

    assert server.is_closed("alice") is True
    assert await _state(sessions, alice) == (True, True)


async def test_an_access_extended_before_its_turn_is_left_alone(sessions, emby):
    """Two are over, and the media server takes long over the first."""
    await _member(sessions)
    bob, server = await _member(sessions, "bob"), emby(alice=False, bob=False)
    server.sessions = [{"Id": "tv-of-bob", "UserId": "bob"}]

    async def bob_is_extended(name, _closed):
        if name == "alice":
            await _extend(sessions, bob)

    server.during = bob_is_extended
    assert (await _hourly_task(sessions))["processed"] == 1

    assert await _state(sessions, bob) == (True, False)
    assert server.signed_out == []


async def test_a_closing_that_fails_stops_no_other(sessions, emby, monkeypatch):
    """The first of three. All those after it failed too, and at each pass."""
    members = [await _member(sessions, name) for name in ("alice", "bob", "carol")]
    emby(alice=False, bob=False, carol=False)
    close = admin_users_expiration.set_emby_user_enabled

    async def not_alice(db, name, *, enabled):
        if name == "alice":
            raise RuntimeError("not her")
        return await close(db, name, enabled=enabled)

    monkeypatch.setattr(admin_users_expiration, "set_emby_user_enabled", not_alice)

    done = await _hourly_task(sessions)

    assert (done["processed"], [error["user_id"] for error in done["errors"]]) == (2, members[:1])
    assert [await _state(sessions, member) for member in members] == [(True, False), (False, True), (False, True)]


@pytest.mark.parametrize("devices", [
    {"error": "busy"}, "busy", 0, None, [], [None], ["busy"], [[]], [{"UserId": "other", "Id": "tv"}, None],
], ids=repr)
async def test_strange_devices_do_not_cancel_the_closing(sessions, emby, devices):
    alice, server = await _member(sessions), emby(alice=False)
    server.sessions = devices

    assert (await _hourly_task(sessions))["errors"] == []

    assert await _state(sessions, alice) == (False, True)
    assert (server.is_closed("alice"), server.signed_out) == (True, [])


@pytest.mark.parametrize("answer", [["busy"], "busy", 5, [], {"Policy": "busy"}, {"Policy": [1]}, {"Policy": None}], ids=repr)
async def test_a_strange_user_does_not_cancel_the_closing_here(sessions, emby, answer):
    alice, server = await _member(sessions), emby(alice=False)
    server.users["alice"] = answer

    await _hourly_task(sessions)

    assert await _state(sessions, alice) == (False, False)
