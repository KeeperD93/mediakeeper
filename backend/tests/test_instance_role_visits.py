"""On a test instance, trying to sign in or opening a page rings nobody's phone:
the devices it holds were copied from the real one, and nobody asked for a message."""
from __future__ import annotations

from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

from constants.env_vars import MK_INSTANCE_ROLE
from constants.notifications import (
    NOTIF_ACHIEVEMENT_UNLOCKED,
    NOTIF_LEVEL_UP,
    NOTIF_NEW_DEVICE,
    NOTIF_SIGN_IN_REFUSED,
)
from models.portal.achievement import Achievement
from services.portal.achievement_defs_standard import STANDARD_DEFS
from services.portal.push import _dispatch
from services.portal.xp import level_floor_xp
from services.security import FAIL_BLOCK_THRESHOLD
from tests._detached_notices_helpers import let_them_run, settle, told
from tests._portal_profile_helpers import PORTAL_COOKIE, portal_token
from tests._signin_media_server_helpers import (
    ACCEPTED,
    WRONG,
    add_member,
    media_server,
    sign_in,
)

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/1.2.3 Safari/537.36"
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:1.2) Gecko/20100101 Firefox/1.2"

EACH_ROLE = pytest.mark.parametrize("role, on_the_phone", [("production", True), ("preprod", False)])


@pytest.fixture
def phones(db_session, monkeypatch):
    """What leaves for the phones, by kind, the notices of a sign-in running for real."""
    let_them_run(db_session, monkeypatch)
    deliver = AsyncMock()
    monkeypatch.setattr(_dispatch, "_deliver", deliver)
    return lambda: [queued.kind for call in deliver.call_args_list for queued in call.args[0]]


async def _bell_and_phone(db_session, phones, kind: str) -> tuple[int, int]:
    await settle()
    return len(await told(db_session, kind)), phones().count(kind)


@pytest.mark.asyncio
@EACH_ROLE
async def test_refused_tries(client, db_session, monkeypatch, phones, role, on_the_phone):
    monkeypatch.setenv(MK_INSTANCE_ROLE, role)
    await add_member(db_session, "alice", emby_id="emby-id-a")

    with media_server(httpx.Response(401)):
        for _ in range(FAIL_BLOCK_THRESHOLD):
            assert (await sign_in(client, "alice", WRONG)).status_code == 401

    assert await _bell_and_phone(db_session, phones, NOTIF_SIGN_IN_REFUSED) == (1, int(on_the_phone))


@pytest.mark.asyncio
@EACH_ROLE
async def test_a_new_device(client, db_session, monkeypatch, phones, role, on_the_phone):
    monkeypatch.setenv(MK_INSTANCE_ROLE, role)
    await add_member(db_session, "alice", emby_id="emby-id-a")

    with media_server(ACCEPTED):
        for agent in (CHROME, FIREFOX):
            client.headers["User-Agent"] = agent
            assert (await sign_in(client, "alice")).status_code == 200
            await settle()

    assert await _bell_and_phone(db_session, phones, NOTIF_NEW_DEVICE) == (1, int(on_the_phone))


@pytest.mark.asyncio
@EACH_ROLE
async def test_a_level_reached_by_opening_the_portal(client, db_session, monkeypatch, phones, role, on_the_phone):
    monkeypatch.setenv(MK_INSTANCE_ROLE, role)
    await add_member(db_session, "alice", emby_id="emby-id-a", xp=level_floor_xp(2) - 1, level=1)
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))

    assert (await client.get("/api/portal/auth/me")).status_code == 200

    assert await _bell_and_phone(db_session, phones, NOTIF_LEVEL_UP) == (1, int(on_the_phone))


@pytest.mark.asyncio
@EACH_ROLE
async def test_a_trophy_won_by_opening_a_page(client, db_session, monkeypatch, phones, role, on_the_phone):
    monkeypatch.setenv(MK_INSTANCE_ROLE, role)
    monkeypatch.setattr(
        "core.database.AsyncSessionLocal",
        sessionmaker(bind=db_session.bind, class_=AsyncSession, expire_on_commit=False),
    )
    monkeypatch.setattr("api.portal.library.avail_svc.get_surprise_pool", AsyncMock(return_value=[]))
    first_surprise = next(a for a in STANDARD_DEFS if a["id"] == "lucky_1")
    db_session.add(Achievement(**first_surprise | {"next_tier_id": None}))
    await add_member(db_session, "alice", emby_id="emby-id-a")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))

    assert (await client.get("/api/portal/library/surprise?kind=movie")).status_code == 200

    assert await _bell_and_phone(db_session, phones, NOTIF_ACHIEVEMENT_UNLOCKED) == (1, int(on_the_phone))
