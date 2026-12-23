"""An account hears about a sign-in from a device it never used, once, and the
sign-in itself never waits for it nor depends on it."""
import pytest
from sqlalchemy import delete, select

from constants.notifications import NOTIF_NEW_DEVICE
from models.portal.account_sign_in import AccountSignIn
from models.user import User
from services.portal import account_notifications
from services.portal.account_notifications import tell_of_new_device
from services.portal.admin_users_security import reset_local_password
from services.portal.gdpr import _collect_full_user_data
from services.security import record_failure, record_success
from tests._detached_notices_helpers import let_them_run, settle, told
from tests._portal_profile_helpers import make_portal_user
from tests._signin_media_server_helpers import (
    ACCEPTED,
    add_member,
    media_server,
    sign_in,
)

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/1.2.3 Safari/537.36"
CHROME_LATER = CHROME.replace("1.2.3", "4.5.6")
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:1.2) Gecko/20100101 Firefox/1.2"
PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 1_2 like Mac OS X) Version/1.2 Mobile Safari/604.1"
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
    assert (await told(db_session, NOTIF_NEW_DEVICE))[0].payload == {"device": ""}


@pytest.mark.asyncio
async def test_an_account_from_before_is_compared_with_what_the_log_still_says(db_session, make_user):
    alice = await make_user("alice")
    # Signed in before anything was kept of it, under her name then under another.
    for agent in (CHROME, FIREFOX):
        await record_success(db_session, HOME, "alice", "portal", agent)

    assert await _signs_in(db_session, alice, FIREFOX) is False
    assert await _signs_in(db_session, alice, PHONE) is True


@pytest.mark.asyncio
async def test_the_log_is_read_whatever_the_accents_of_the_account_are_made_of(db_session, make_user):
    elodie = await make_user("e\u0301lodie")
    await record_success(db_session, HOME, "\u00e9lodie", "portal", CHROME)

    assert await _signs_in(db_session, elodie, FIREFOX, name="name-on-emby") is True


@pytest.mark.asyncio
@pytest.mark.parametrize("account", ["e\u0301lodie", "another-name-here"])
async def test_the_devices_an_older_version_logged_are_known(db_session, make_user, account):
    """It kept the accent as it was typed."""
    elodie = await make_user(account)
    for agent in (CHROME, FIREFOX):
        await record_success(db_session, HOME, "e\u0301lodie", "portal", agent)

    told_of = [await _signs_in(db_session, elodie, agent, name="\u00e9lodie") for agent in (CHROME, PHONE, FIREFOX)]

    assert told_of == [False, True, False]
    assert set(await db_session.scalars(select(AccountSignIn.name))) == {"\u00e9lodie"}


@pytest.mark.asyncio
async def test_a_dormant_account_whose_log_was_emptied_still_hears_of_an_intruder(
    client, db_session, monkeypatch
):
    let_them_run(db_session, monkeypatch)
    member = await add_member(db_session, "member-a", emby_id="emby-id-a", last_login_user_agent=CHROME)

    with media_server(ACCEPTED):
        for agent in (FIREFOX, CHROME):
            client.headers["User-Agent"] = agent
            assert (await sign_in(client)).status_code == 200
            await settle()

    # The intruder's, and not the one its owner always used.
    rows = await told(db_session, NOTIF_NEW_DEVICE)
    assert [(n.user_id, n.payload["device"]) for n in rows] == [(member.id, "Firefox · Linux")]


@pytest.mark.asyncio
@pytest.mark.parametrize("kept", [True, False], ids=["devices-known", "only-in-the-log"])
async def test_every_device_is_told_again_after_the_administration_reset_the_password(
    db_session, admin_user, kept
):
    alice, profile = await make_portal_user(db_session, username="alice", emby_user_id=None)
    profile.source = "local"
    # The owner's, then the intruder's the password was reset for.
    for agent in (CHROME, FIREFOX):
        if kept:
            await _signs_in(db_session, alice, agent)
        else:
            await record_success(db_session, HOME, "alice", "portal", agent)

    await reset_local_password(db_session, profile, alice, admin_user_id=admin_user.id)

    # What stands for the forgotten ones is no device they signed in with.
    assert (await _collect_full_user_data(db_session, alice, profile))["account_sign_ins"] == []
    assert [await _signs_in(db_session, alice, agent) for agent in (FIREFOX, CHROME)] == [True, True]
    assert [await _signs_in(db_session, alice, agent) for agent in (FIREFOX, CHROME)] == [False, False]


@pytest.mark.asyncio
async def test_a_name_given_to_somebody_else_starts_from_nothing(db_session, make_user):
    first = await make_user("alice")
    await _signs_in(db_session, first, CHROME)
    await db_session.execute(delete(User).where(User.id == first.id))
    await db_session.commit()
    db_session.expunge_all()

    second = await make_user("alice")

    assert await _signs_in(db_session, second, FIREFOX) is False
    assert await told(db_session, NOTIF_NEW_DEVICE) == []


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
