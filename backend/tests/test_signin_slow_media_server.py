"""The media server may take long to judge a password. Whoever is signed in does not wait, and what the
sign-in knew of the account and its blocks before is not trusted after."""
import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from functools import partial
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import AsyncAdaptedQueuePool

import main
from api.auth import _media_server
from api.auth._media_server import SIGN_INS_AT_ONCE
from core import app_startup, http_client
from core.database import get_db
from models.portal.profile import UserProfile
from models.user import User
from services.emby import config as emby_config
from services.emby import users as emby_users
from services.portal.admin_users_actions import set_account_active, set_emby_account
from services.portal.admin_users_expiration import expire_profile_if_due
from services.portal.admin_users_lifecycle import soft_delete_user
from services.portal.admin_users_security import force_logout
from services.security import create_block
from services.settings import get_active_media_source, set_setting
from tests._empty_schema import empty_schema
from tests._portal_profile_helpers import make_portal_user, portal_token
from tests._session_tokens import session_token
from tests._signin_media_server_helpers import (
    EMBY,
    WRONG,
    accepted,
    add_member,
    failures,
    media_server,
    sign_in,
)

pytestmark = pytest.mark.asyncio

HERE = "127.0.0.1"  # What the client of the tests signs in from.


# Whoever is signed in does not wait


@pytest.fixture
async def site(workspace_tmp_path, monkeypatch):
    """The application on a database behind a real pool, as in production."""
    path = workspace_tmp_path / "site.sqlite"
    path.write_bytes(empty_schema())
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path.as_posix()}",
        poolclass=AsyncAdaptedQueuePool, pool_size=5, max_overflow=10, pool_timeout=1,
    )
    session = async_sessionmaker(engine, expire_on_commit=False)
    async with session() as db:
        await make_portal_user(db, username="alice")
        await _configure_emby(db)

    async def a_session():
        async with session() as db:
            yield db

    monkeypatch.setitem(main.app.dependency_overrides, get_db, a_session)
    monkeypatch.setattr(app_startup, "_db_ready", True)
    yield engine
    await engine.dispose()


async def _configure_emby(db: AsyncSession) -> None:
    for field, value in {"enabled": "true", "url": "http://emby.test", "api_key": "key"}.items():
        await set_setting(db, f"emby.{field}", value)


def device_at(number: int, **options) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=main.app, client=(f"192.0.2.{number}", 1))
    return httpx.AsyncClient(transport=transport, base_url="http://test", **options)


async def test_twenty_sign_ins_waiting_for_the_media_server_hold_back_nobody_signed_in(site, monkeypatch):
    """Whatever it is asked on the way: only the network is played here. Those whose turn has
    not come hold nothing either."""
    asked, answers = 0, asyncio.Event()
    everyone_asked = asyncio.Event()

    async def takes_its_time(*_args, **_kwargs):
        nonlocal asked
        asked += 1
        if asked == SIGN_INS_AT_ONCE:
            everyone_asked.set()
        await answers.wait()
        return httpx.Response(503)

    monkeypatch.setattr(http_client, "_internal_client", SimpleNamespace(get=takes_its_time, post=takes_its_time))

    async def signs_in(number: int) -> int:
        async with device_at(number) as device:
            return (await sign_in(device, f"member-{number}")).status_code

    async with asyncio.timeout(20):
        waiting = [asyncio.create_task(signs_in(number)) for number in range(1, 21)]
        try:
            async with asyncio.timeout(8):
                await everyone_asked.wait()
                # The others are still on their way to their turn, and the pool tells nobody.
                while site.pool.checkedout():  # noqa: ASYNC110
                    await asyncio.sleep(0.01)
            asked_at_once = asked
            async with device_at(100, cookies={"rq_token": portal_token("alice")}) as alice:
                page = await alice.get("/api/portal/notifications/count")
        finally:
            answers.set()
            ended = await asyncio.gather(*waiting, return_exceptions=True)

    assert (page.status_code, asked_at_once) == (200, SIGN_INS_AT_ONCE)
    assert (asked, ended) == (20, [503] * 20)


async def test_a_turn_lasts_until_the_refusal_is_counted(site, monkeypatch):
    """Given back sooner, it would have the next of a burst judged ahead of the block."""
    seen, count = [], _media_server._count_refused_try

    async def refuses(*_args, **_kwargs):
        seen.append("judged")
        return httpx.Response(401)

    async def takes_its_time(*args, **kwargs):
        await asyncio.sleep(0.1)  # Enough for the other to be judged, were it their turn.
        await count(*args, **kwargs)
        seen.append("counted")

    monkeypatch.setattr(_media_server, "_turns", asyncio.Semaphore(1))
    monkeypatch.setattr(_media_server, "_count_refused_try", takes_its_time)
    monkeypatch.setattr(http_client, "_internal_client", SimpleNamespace(post=refuses))
    async with asyncio.timeout(20), device_at(1) as one, device_at(2) as other:
        answers = await asyncio.gather(sign_in(one, "member-1"), sign_in(other, "member-2"))

    assert [answer.status_code for answer in answers] == [401, 401]
    assert seen == ["judged", "counted"] * 2


async def test_the_address_of_the_media_server_is_read_without_asking_it(client, db_session, admin_user, monkeypatch):
    """Every page that talks to it reads that address, the database held. Its own id only goes
    with the links of the dashboard."""
    await _configure_emby(db_session)
    monkeypatch.setattr("services.settings._emby_urls._emby_server_id_cache", {})
    asked = AsyncMock(return_value=httpx.Response(200, json={"Id": "server-1"}))
    monkeypatch.setattr(http_client, "_internal_client", SimpleNamespace(get=asked))

    source = await get_active_media_source(db_session)
    assert (source["url"], source["api_key"]) == ("http://emby.test", "key")
    asked.assert_not_awaited()

    client.cookies.set("mk_token", session_token("admin", "admin"))
    tools = (await client.get("/api/settings/tools")).json()
    assert tools["emby"]["server_id"] == "server-1"
    asked.assert_awaited_once()


class _MediaServer:
    """One that knows a user, and notes whether the database was held while it was asked."""

    def __init__(self, db: AsyncSession) -> None:
        self.db, self.held = db, []

    async def get(self, url, **_):
        self.held.append(self.db.in_transaction())
        if url.endswith("/Sessions"):
            return httpx.Response(200, json=[{"Id": "session-1", "UserId": "emby-id-a"}])
        return httpx.Response(200, json={"Id": "emby-id-a", "Policy": {"IsDisabled": False}})

    async def post(self, *_args, **_):
        self.held.append(self.db.in_transaction())
        return httpx.Response(204)


@pytest.fixture
def emby(db_session, monkeypatch) -> Iterator[_MediaServer]:
    """Its address read from the database, as the first call after a while does."""
    async def configured(db):
        await db.execute(select(User.id))
        return EMBY

    server = _MediaServer(db_session)
    monkeypatch.setattr(emby_users, "get_internal_client", lambda: server)
    monkeypatch.setattr(emby_config, "get_active_media_source", configured)
    emby_config._reset_config_cache()
    yield server
    emby_config._reset_config_cache()


async def test_an_access_that_ended_holds_nothing_while_it_is_closed_there(db_session, emby):
    """Signing in may be what closes it: four more calls to the media server."""
    member = await add_member(db_session, emby_id="emby-id-a", access_end_date=datetime.now(UTC) - timedelta(days=1))
    profile = await db_session.scalar(select(UserProfile))

    assert await expire_profile_if_due(db_session, profile, member) is True

    assert emby.held == [False] * 4
    assert (profile.account_active, profile.emby_is_disabled, member.is_active) == (False, True, False)


async def test_an_administrator_who_blocks_a_member_there_holds_nothing_either(db_session, emby):
    await add_member(db_session, emby_id="emby-id-a")
    profile = await db_session.scalar(select(UserProfile))

    assert await set_emby_account(db_session, profile, enabled=False, admin_user_id=None) == {"ok": True}

    assert emby.held == [False] * 4
    assert profile.emby_is_disabled is True


# What changed meanwhile


@contextmanager
def _meanwhile(db_session, act, answer):
    """The media server gives this answer, once ``act`` was done on a session of its own."""
    async def slow(*_args, **_kwargs):
        async with AsyncSession(db_session.bind, expire_on_commit=False) as other:
            await act(other)
        return answer

    with media_server(raises=slow) as http:
        yield http


def _by_an_admin(change, **more):
    async def act(db):
        profile, user = (await db.execute(
            select(UserProfile, User).join(User, User.id == UserProfile.user_id).where(User.username == "member-a")
        )).one()
        await change(db, profile, user, admin_user_id=None, **more)
    return act


async def _access_ended(db):
    await db.execute(update(UserProfile).values(access_end_date=datetime.now(UTC) - timedelta(minutes=1)))
    await db.commit()


async def _gone(db):
    await db.delete(await db.scalar(select(User).where(User.username == "member-a")))
    await db.commit()


async def _given_to_somebody_else(db):
    await db.execute(update(UserProfile).values(emby_user_id="emby-id-other"))
    await db.commit()


def _blocked(**block):
    return partial(create_block, admin_id=None, **{"ip": None, "username": None, "scope": "portal", "permanent": True, **block})


@pytest.mark.parametrize(("act", "refusal"), [
    (_by_an_admin(set_account_active, active=False), (403, "account_disabled")),
    (_by_an_admin(soft_delete_user), (403, "account_disabled")),
    (_access_ended, (403, "account_disabled")),
    (_by_an_admin(force_logout), (401, "invalid_credentials")),
    (_gone, (401, "invalid_credentials")),
    (_given_to_somebody_else, (403, "account_not_linked")),
    (_blocked(username="member-a"), (429, "login_blocked")),
    (_blocked(username="typed-name"), (429, "login_blocked")),
    (_blocked(username="typed-name", scope="admin"), (429, "login_blocked")),
    (_blocked(ip=HERE), (429, "login_blocked")),
], ids=["switched off", "deleted", "access ended", "signed out", "gone", "link given away",
        "blocked", "blocked by the name typed", "blocked by that name on the backoffice", "address blocked"])
async def test_what_an_administrator_does_meanwhile_holds(client, db_session, act, refusal):
    await add_member(db_session, emby_id="emby-id-a")

    with _meanwhile(db_session, act, accepted()):
        answer = await sign_in(client, "typed-name", "any")

    assert (answer.status_code, answer.json()["detail"]) == refusal
    assert "rq_token" not in answer.cookies


async def test_the_member_already_read_by_their_name_is_read_again(client, db_session):
    """Typed as the account is called, it is known before the media server is asked."""
    await add_member(db_session, emby_id="emby-id-a")
    with _meanwhile(db_session, _by_an_admin(set_account_active, active=False), accepted()):
        answer = await sign_in(client, password="any")
    assert (answer.status_code, answer.json()["detail"]) == (403, "account_disabled")


@pytest.mark.parametrize("emby_id", ["emby-id-a", None], ids=["by its link", "by its name"])
async def test_an_account_let_in_meanwhile_is_open(client, db_session, emby_id):
    await add_member(db_session, emby_id=emby_id, active=False, account_active=False)
    with _meanwhile(db_session, _by_an_admin(set_account_active, active=True), accepted()):
        answer = await sign_in(client, password="any")
    assert answer.status_code == 200
    assert (await client.get("/api/portal/auth/me")).status_code == 200


@pytest.mark.parametrize("answer", [accepted(), httpx.Response(401)], ids=["the right password", "a wrong one"])
@pytest.mark.parametrize("admin", [False, True], ids=["member", "administrator"])
async def test_a_try_that_ends_under_a_block_learns_nothing(client, db_session, monkeypatch, answer, admin):
    """Sent before the block with a hundred others, it is told what the next ones are."""
    if admin:
        monkeypatch.setenv("MK_ADMIN_USERS", "admin,member-a")
        user = await add_member(db_session, emby_id="emby-id-a", role="admin")
        user.hashed_password = "$2b$04$" + "x" * 53  # A password of its own: not the placeholder.
        await db_session.commit()
    else:
        await add_member(db_session, emby_id="emby-id-a")

    with _meanwhile(db_session, _blocked(username="member-a"), answer):
        told = await sign_in(client, password=WRONG)

    assert (told.status_code, told.json()["detail"]) == (429, "login_blocked")
    # The local password of an administrator was judged, and was wrong: that try counts.
    assert await failures(db_session) == (["admin"] if admin else [])
