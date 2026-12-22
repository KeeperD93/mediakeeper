"""An account hears about a sign-in from a device it never used, once, and the
sign-in itself never waits for it nor depends on it."""
import pytest

from constants.notifications import NOTIF_NEW_DEVICE
from services.portal import account_notifications
from services.portal.account_notifications import tell_of_new_device
from services.security import record_failure, record_success
from tests._detached_notices_helpers import let_them_run, settle, told
from tests._signin_media_server_helpers import (
    ACCEPTED,
    add_member,
    media_server,
    sign_in,
)

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/1.2.3 Safari/537.36"
CHROME_LATER = CHROME.replace("1.2.3", "4.5.6")
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:1.2) Gecko/20100101 Firefox/1.2"
HOME, AWAY = "198.51.100.1", "203.0.113.9"


async def _signs_in(db, user, agent, *, ip=HOME, name=None, scope="portal") -> bool:
    attempt_id = await record_success(db, ip, name or user.username, scope, agent)
    return await tell_of_new_device(db, user.id, attempt_id)


@pytest.mark.asyncio
async def test_the_first_sign_in_of_an_account_says_nothing(db_session, make_user):
    alice = await make_user("alice")

    assert await _signs_in(db_session, alice, CHROME) is False
    assert await told(db_session, NOTIF_NEW_DEVICE) == []


@pytest.mark.asyncio
async def test_a_device_never_seen_is_told_once_and_without_its_address(db_session, make_user):
    alice = await make_user("alice")
    await _signs_in(db_session, alice, CHROME)

    assert await _signs_in(db_session, alice, FIREFOX, ip=AWAY) is True
    # The pass saved its own work: nothing left for a later rollback to undo.
    await db_session.rollback()
    assert await _signs_in(db_session, alice, FIREFOX, ip=AWAY) is False

    rows = await told(db_session, NOTIF_NEW_DEVICE)
    assert [(n.user_id, n.payload) for n in rows] == [(alice.id, {"device": "Firefox · Linux"})]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("agent", "ip", "scope"),
    [(CHROME, AWAY, "portal"), (CHROME_LATER, HOME, "portal"), (CHROME, HOME, "admin")],
    ids=["another-address", "an-updated-browser", "the-other-door"],
)
async def test_a_device_already_used_says_nothing(db_session, make_user, agent, ip, scope):
    alice = await make_user("alice")
    await _signs_in(db_session, alice, CHROME)

    assert await _signs_in(db_session, alice, agent, ip=ip, scope=scope) is False


@pytest.mark.asyncio
async def test_someone_else_device_does_not_vouch_for_this_account(db_session, make_user):
    alice, bob = await make_user("alice"), await make_user("bob")
    await _signs_in(db_session, alice, CHROME)
    await _signs_in(db_session, bob, FIREFOX)

    assert await _signs_in(db_session, alice, FIREFOX) is True


@pytest.mark.asyncio
async def test_neither_a_refused_try_nor_a_password_change_makes_a_device_known(db_session, make_user):
    alice = await make_user("alice")
    await _signs_in(db_session, alice, CHROME)
    await record_failure(db_session, AWAY, "alice", "portal", FIREFOX)
    await record_success(db_session, AWAY, "alice", "admin_password", FIREFOX)

    assert await _signs_in(db_session, alice, FIREFOX) is True


@pytest.mark.asyncio
async def test_a_device_known_under_the_name_the_media_server_uses_is_known(db_session, make_user):
    alice = await make_user("alice")
    await _signs_in(db_session, alice, CHROME)
    await _signs_in(db_session, alice, FIREFOX, name="alice-renamed")

    assert await _signs_in(db_session, alice, FIREFOX, name="alice-renamed") is False
    assert len(await told(db_session, NOTIF_NEW_DEVICE)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("first", [0, 1], ids=["in-order", "the-later-one-first"])
async def test_two_sign_ins_at_once_from_the_same_device_tell_it_once(db_session, make_user, first):
    alice = await make_user("alice")
    await _signs_in(db_session, alice, CHROME)
    attempts = [
        await record_success(db_session, AWAY, "alice", "portal", FIREFOX) for _ in range(2)
    ]

    results = [
        await tell_of_new_device(db_session, alice.id, attempts[i]) for i in (first, 1 - first)
    ]

    assert results.count(True) == 1
    assert len(await told(db_session, NOTIF_NEW_DEVICE)) == 1


@pytest.mark.asyncio
async def test_the_same_sign_in_handed_over_twice_is_told_once(db_session, make_user):
    alice = await make_user("alice")
    await _signs_in(db_session, alice, CHROME)
    attempt_id = await record_success(db_session, AWAY, "alice", "portal", FIREFOX)

    assert await tell_of_new_device(db_session, alice.id, attempt_id) is True
    assert await tell_of_new_device(db_session, alice.id, attempt_id) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("agent", ["synthetic-client/1.2.3", None])
async def test_a_device_nothing_names_is_told_as_such(db_session, make_user, agent):
    alice = await make_user("alice")
    await _signs_in(db_session, alice, CHROME)

    assert await _signs_in(db_session, alice, agent) is True
    assert (await told(db_session, NOTIF_NEW_DEVICE))[0].payload == {"device": None}


@pytest.mark.asyncio
async def test_signing_in_to_the_portal_tells_the_owner_behind_the_answer(
    client, db_session, monkeypatch
):
    let_them_run(db_session, monkeypatch)
    member = await add_member(db_session, "member-a", emby_id="emby-id-a")

    with media_server(ACCEPTED):
        for agent in (CHROME, FIREFOX, FIREFOX):
            client.headers["User-Agent"] = agent
            assert (await sign_in(client)).status_code == 200
            await settle()

    rows = await told(db_session, NOTIF_NEW_DEVICE)
    assert [(n.user_id, n.payload["device"]) for n in rows] == [(member.id, "Firefox · Linux")]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/auth/login", "/api/auth/portal-login"])
async def test_the_administrator_is_told_through_both_doors(
    client, db_session, admin_user, monkeypatch, path
):
    let_them_run(db_session, monkeypatch)
    body = {"username": "admin", "password": "TestPassword123!"}

    for agent in (CHROME, FIREFOX):
        client.headers["User-Agent"] = agent
        assert (await client.post(path, json=body)).status_code == 200
        await settle()

    assert [n.user_id for n in await told(db_session, NOTIF_NEW_DEVICE)] == [admin_user.id]


@pytest.mark.asyncio
async def test_a_notice_that_breaks_leaves_the_sign_in_alone(
    client, db_session, monkeypatch, caplog
):
    let_them_run(db_session, monkeypatch)
    await add_member(db_session, "member-a", emby_id="emby-id-a")

    async def tell_of_new_device(*_args) -> bool:
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(account_notifications, "tell_of_new_device", tell_of_new_device)

    with media_server(ACCEPTED):
        response = await sign_in(client)
        await settle()

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert "synthetic failure" in caplog.text
