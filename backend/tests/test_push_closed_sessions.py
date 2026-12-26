"""Whatever closes the sessions of an account silences the phones they were held from, a lost one
among them. Signed in again on one, its owner has nothing to turn on again."""
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, update

from constants.notifications import (
    NOTIF_ADMIN_MESSAGE,
    NOTIF_NEW_DEVICE,
    NOTIF_PASSWORD_CHANGED,
)
from constants.push import SENT
from core.rate_limit import limiter
from models.portal.profile import UserProfile
from models.portal.push_subscription import PushSubscription
from models.user import User
from services import auth_sessions
from services.portal import notifications as bell
from services.portal import push
from services.portal.push._store import ready_devices
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._push_bench import PushBench
from tests._session_tokens import session_token

USERS = "/api/portal/admin/users"
RELEASE = "/api/portal/push/release"
PHONE = {"endpoint": "https://push.example.net/phone"}
COMPUTER = {"endpoint": "https://push.example.net/computer"}
KEYS = {"p256dh": "BKw0VvJ7VPC_0VrDhcGD3oGpj1w323Lfawax", "auth": "MDEyMzQ1Njc4OWFiY2RlZg"}


@pytest.fixture(autouse=True)
def _no_limit():
    limiter.enabled = False
    yield
    limiter.enabled = True


@pytest.fixture
async def alice(db_session):
    user, profile = await make_portal_user(db_session, username="alice")
    profile.source = "local"
    db_session.add(PushSubscription(user_id=user.id, p256dh="k", auth="a", **PHONE))
    await db_session.commit()
    return user, profile


async def _rings(db, user_id: int) -> bool:
    db.expire_all()
    return bool(await ready_devices(db, [user_id]))


def _as_admin(client) -> None:
    client.cookies.set("mk_token", session_token("admin", "admin"))


@pytest.mark.parametrize(("closing", "opening_again"), [
    ([("POST", "/force-logout", {})], []),
    ([("POST", "/reset-password", {})], []),
    ([("PATCH", "/active", {"active": False})], [("PATCH", "/active", {"active": True})]),
    ([("DELETE", "", None)], [("POST", "/restore", {})]),
])
async def test_the_phone_is_silent_until_its_owner_signs_in_on_it(
    client, db_session, admin_user, alice, closing, opening_again,
):
    user, profile = alice
    user_id, base = user.id, f"{USERS}/{profile.id}"
    assert await _rings(db_session, user_id)

    _as_admin(client)
    for method, path, body in closing + opening_again:
        done = await client.request(method, base + path, json=body)
        assert done.status_code == 200, done.text
        assert not await _rings(db_session, user_id)

    await db_session.execute(update(User).where(User.id == user_id).values(must_change_password=False))
    await db_session.commit()
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    assert (await client.post(RELEASE, json=PHONE)).status_code == 200
    assert await _rings(db_session, user_id)


async def test_a_block_of_the_name_does_the_same(client, db_session, admin_user, alice):
    _as_admin(client)
    blocked = await client.post(
        "/api/security/blocks", json={"username": "alice", "scope": "portal", "permanent": True},
    )
    assert blocked.status_code == 200, blocked.text
    assert not await _rings(db_session, alice[0].id)


async def test_turned_on_after_that_it_rings_at_once(client, db_session, admin_user, alice):
    _as_admin(client)
    await client.post(f"{USERS}/{alice[1].id}/force-logout", json={})

    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    assert (await client.post("/api/portal/push/subscribe", json=PHONE | KEYS)).status_code == 200
    assert await _rings(db_session, alice[0].id)


async def test_a_phone_never_signed_out_is_left_as_it_was(client, db_session, alice):
    held_since = select(PushSubscription.created_at)
    before = await db_session.scalar(held_since)
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    await client.post(RELEASE, json=PHONE)
    assert await db_session.scalar(held_since) == before


async def test_only_the_news_of_the_password_still_reaches_it(client, db_session, admin_user, monkeypatch):
    """Its owner must hear of it, if it was not them."""
    bench = await PushBench(db_session, monkeypatch).open()
    user, profile = await make_portal_user(db_session, username="alice")
    await bench.give_phone(user.id, "phone")
    _as_admin(client)
    await client.post(f"{USERS}/{profile.id}/force-logout", json={})

    await bench.tell(user.id, NOTIF_ADMIN_MESSAGE, {"title": "Test", "message": "Private"})
    assert bench.got == []
    await bench.tell(user.id, NOTIF_PASSWORD_CHANGED)
    assert [endpoint for endpoint, _ in bench.got] == ["https://push.example.net/phone"]


async def test_what_leaves_with_that_news_does_not_reach_it(client, db_session, admin_user, monkeypatch):
    bench = await PushBench(db_session, monkeypatch).open()
    user, profile = await make_portal_user(db_session, username="alice")
    for name in ("phone", "computer"):
        await bench.give_phone(user.id, name)
    _as_admin(client)
    await client.post(f"{USERS}/{profile.id}/force-logout", json={})
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    await client.post(RELEASE, json=COMPUTER)

    await bell.create(db_session, user.id, NOTIF_PASSWORD_CHANGED)
    await bell.create(db_session, user.id, NOTIF_NEW_DEVICE)
    await db_session.commit()
    await bench.let_go()

    assert [endpoint for endpoint, _ in bench.got] == [COMPUTER["endpoint"]] * 2


async def test_the_page_of_the_devices_counts_those_that_ring(client, db_session, admin_user, monkeypatch):
    """The test reaches them, the list shows them, and the browser knows whether it is one."""
    bench = await PushBench(db_session, monkeypatch).open()
    user, profile = await make_portal_user(db_session, username="alice")
    for name in ("phone", "computer"):
        await bench.give_phone(user.id, name)
    _as_admin(client)
    await client.post(f"{USERS}/{profile.id}/force-logout", json={})
    asked = []

    async def send(endpoint, **_):
        asked.append(endpoint)
        return SENT

    monkeypatch.setattr(push, "send_to_device", send)
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))

    async def seen() -> tuple:
        listed = (await client.get("/api/portal/push/devices")).json()["devices"]
        held = [(await client.post("/api/portal/push/held", json=box)).json()["held"] for box in (PHONE, COMPUTER)]
        return [device["label"] for device in listed], held

    assert await seen() == ([], [False, False])
    assert (await client.post("/api/portal/push/test")).status_code == 404

    await client.post(RELEASE, json=COMPUTER)
    assert await seen() == (["computer"], [False, True])
    assert (await client.post("/api/portal/push/test")).json()["reached"] == 1
    assert asked == [COMPUTER["endpoint"]]


@pytest.mark.parametrize(("path", "box"), [("/api/portal/push/subscribe", PHONE | KEYS), (RELEASE, PHONE)])
async def test_signed_out_while_it_asks_a_phone_stays_silent(client, db_session, alice, monkeypatch, path, box):
    """``test_postgres_sessions`` plays both at the same moment."""
    read_the_account = auth_sessions._ensure_not_blocked_there

    async def signed_out_just_after(db, *args):
        await read_the_account(db, *args)
        await db.execute(
            update(UserProfile).values(tokens_invalidated_at=datetime.now(UTC)).execution_options(synchronize_session=False)
        )
        await db.commit()

    monkeypatch.setattr(auth_sessions, "_ensure_not_blocked_there", signed_out_just_after)
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    answer = await client.post(path, json=box)
    assert (answer.status_code, answer.json()["detail"]) == (401, "session_revoked")
    assert not await _rings(db_session, alice[0].id)
