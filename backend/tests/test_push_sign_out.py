"""A browser and its notifications around a sign-out: whether they are this account's, that
they stop with the session, and the mark it knows the account by later."""
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select, update

from constants.auth import COOKIE_NAME, NOT_AUTHENTICATED
from constants.push import VAPID_PRIVATE_SETTING
from models.portal.push_subscription import PushSubscription
from models.settings import Setting
from services.portal.push import account_mark, ensure_keys, forget_device
from services.portal.push._keys import VapidKeys
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._session_tokens import session_token

HELD = "/api/portal/push/held"
LOGOUT = "/api/auth/logout"
RELEASE = "/api/portal/push/release"
BROWSER = {"endpoint": "https://push.example.net/push/JzLQ3raZJfFBR0aqvOMsLrt54w4rJUsV"}
OTHER_BROWSER = {"endpoint": "https://push.example.net/push/8kQpR2vXmN4bL7wT1yZ3cF6hJ9sA5dE0"}


@pytest.fixture
async def household(client, db_session):
    """Alice's notifications reach the browser, and those of another one too. Signing
    somebody in there is up to each test."""
    ids = {}
    for name in ("alice", "bob"):
        ids[name] = (await make_portal_user(db_session, username=name))[0].id
    for browser in (BROWSER, OTHER_BROWSER):
        db_session.add(PushSubscription(user_id=ids["alice"], p256dh="k", auth="a", **browser))
    await ensure_keys(db_session)
    await db_session.commit()
    return ids


def _sign_in(client, name: str) -> None:
    client.cookies.set(PORTAL_COOKIE, portal_token(name))


async def _mark(client) -> str:
    return (await client.get("/api/portal/push/key")).json()["mark"]


def _closed_by(response) -> bool:
    return any(line.startswith(f'{PORTAL_COOKIE}="";') for line in response.headers.get_list("set-cookie"))


async def _addresses(db_session) -> list[str]:
    return list(await db_session.scalars(select(PushSubscription.endpoint)))


@pytest.mark.asyncio
async def test_a_browser_is_told_whose_notifications_it_gets(client, household):
    _sign_in(client, "alice")
    assert (await client.post(HELD, json=BROWSER)).json() == {"held": True}
    unknown = {"endpoint": "https://push.example.net/push/unknown"}
    assert (await client.post(HELD, json=unknown)).json() == {"held": False}

    _sign_in(client, "bob")
    assert (await client.post(HELD, json=BROWSER)).json() == {"held": False}


@pytest.mark.asyncio
async def test_signing_out_stops_this_browser_alone(client, db_session, household):
    _sign_in(client, "alice")
    mark = await _mark(client)

    r = await client.post(LOGOUT, json=BROWSER)

    assert (r.status_code, r.json()) == (200, {"success": True, "mark": mark})
    assert await _addresses(db_session) == [OTHER_BROWSER["endpoint"]]
    assert _closed_by(r)


@pytest.mark.asyncio
@pytest.mark.parametrize("sent", [{}, {"json": {"endpoint": None}}])
async def test_a_browser_without_notifications_signs_out_all_the_same(client, db_session, household, sent):
    """No address either from the sign-out a restart forces, which stops nothing."""
    _sign_in(client, "alice")

    r = await client.post(LOGOUT, **sent)

    assert (r.status_code, r.json()) == (200, {"success": True, "mark": None})
    assert len(await _addresses(db_session)) == 2
    assert _closed_by(r)


@pytest.mark.asyncio
async def test_notifications_that_do_not_stop_keep_nobody_signed_in(client, db_session, household, caplog):
    """The browser lets go by itself: only the mark is lost."""
    _sign_in(client, "alice")

    broken = AsyncMock(side_effect=RuntimeError(f"simulated failure on {BROWSER['endpoint']}"))
    with patch("services.portal.push._store.read_keys", new=broken):
        r = await client.post(LOGOUT, json=BROWSER)

    broken.assert_awaited_once()
    assert (r.status_code, r.json()) == (200, {"success": True, "mark": None})
    assert _closed_by(r)
    # Whoever knows the address can write to the device: it stays out of the log.
    assert "Notifications not stopped" in caplog.text
    assert BROWSER["endpoint"] not in caplog.text
    # The session of the request takes what was half done along.
    await db_session.rollback()
    assert len(await _addresses(db_session)) == 2


@pytest.mark.asyncio
async def test_what_was_left_of_somebody_else_stops_too_and_stays_theirs(
    client, db_session, household
):
    """Alice's session ran out here, then Bob signed in, and now signs out."""
    _sign_in(client, "alice")
    alice = await _mark(client)
    _sign_in(client, "bob")
    bob = await _mark(client)

    released = (await client.post(LOGOUT, json=BROWSER)).json()["mark"]

    assert released == alice != bob
    assert BROWSER["endpoint"] not in await _addresses(db_session)


@pytest.mark.asyncio
async def test_the_next_account_signed_in_stops_those_of_the_one_before(client, db_session, household):
    """Alice's session ran out here: coming back changes nothing, Bob coming does."""
    _sign_in(client, "alice")
    alice = await _mark(client)
    assert (await client.post(RELEASE, json=BROWSER)).json()["mark"] is None
    assert len(await _addresses(db_session)) == 2

    _sign_in(client, "bob")
    r = await client.post(RELEASE, json=BROWSER)

    assert (r.status_code, r.json()["mark"]) == (200, alice)
    assert await _addresses(db_session) == [OTHER_BROWSER["endpoint"]]


@pytest.mark.asyncio
async def test_opening_the_portal_makes_no_pair(client, db_session, household):
    """The encryption key may only be missing for a while: another pair would leave every phone deaf."""
    _sign_in(client, "alice")
    known = (await client.get("/api/portal/push/key")).json()["key"]
    private = await db_session.scalar(select(Setting).where(Setting.key == VAPID_PRIVATE_SETTING))
    private.value = unreadable = "fernet:v1:written-with-another-key"
    await db_session.commit()

    r = await client.post(RELEASE, json=BROWSER)
    asked = await client.get("/api/portal/push/key", params={"make": False})

    assert r.json() == {"mark": None, "key": known}
    assert asked.json() == {"key": None, "ready": False, "mark": None}
    await db_session.refresh(private)
    assert private.value == unreadable


@pytest.mark.asyncio
async def test_a_browser_nobody_turned_them_on_for_has_no_mark_to_keep(client, household):
    _sign_in(client, "bob")
    await client.post(LOGOUT, json=BROWSER)

    r = await client.post(LOGOUT, json=BROWSER)

    assert (r.status_code, r.json()["mark"]) == (200, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(("route", "answer"), [
    (HELD, (401, {"detail": NOT_AUTHENTICATED})),
    (RELEASE, (401, {"detail": NOT_AUTHENTICATED})),
    # Signing out twice is no error.
    (LOGOUT, (200, {"success": True, "mark": None})),
])
async def test_a_visitor_learns_and_stops_nothing(client, db_session, household, route, answer):
    r = await client.post(route, json=BROWSER)

    assert (r.status_code, r.json()) == answer
    assert len(await _addresses(db_session)) == 2


@pytest.mark.asyncio
async def test_a_session_of_the_backoffice_alone_stops_them_too(client, admin_user, db_session, household):
    client.cookies.set(COOKIE_NAME, session_token("admin", "admin"))

    assert (await client.post(LOGOUT, json=BROWSER)).json()["mark"]
    assert BROWSER["endpoint"] not in await _addresses(db_session)


@pytest.mark.asyncio
async def test_a_device_taken_over_meanwhile_stays_with_its_new_account(client, db_session, household):
    """Bob turns his notifications on just as Alice signs out from another tab."""
    _sign_in(client, "alice")

    async def after_bob(db, user_id, *, endpoint):
        await db.execute(
            update(PushSubscription).where(PushSubscription.endpoint == endpoint)
            .values(user_id=household["bob"])
        )
        return await forget_device(db, user_id, endpoint=endpoint)

    with patch("services.portal.push._store.forget_device", new=after_bob):
        assert (await client.post(LOGOUT, json=BROWSER)).json()["mark"] is None

    assert BROWSER["endpoint"] in await _addresses(db_session)


@pytest.mark.asyncio
@pytest.mark.parametrize("route", [HELD, RELEASE])
async def test_a_malformed_address_is_refused(client, household, route):
    _sign_in(client, "alice")
    for body in ({}, {"endpoint": ""}, {"endpoint": "x" * 501}, {**BROWSER, "user_id": 1}):
        assert (await client.post(route, json=body)).status_code == 422


@pytest.mark.asyncio
async def test_an_address_too_long_to_be_held_keeps_nobody_signed_in(client, household):
    _sign_in(client, "alice")

    r = await client.post(LOGOUT, json={"endpoint": "https://push.example.net/" + "x" * 1000})

    assert r.status_code == 200
    assert _closed_by(r)


def test_a_mark_is_steady_and_says_nothing_of_the_account():
    keys = VapidKeys(private_pem="test-private-half", public_raw="p", subject="s")
    other_instance = VapidKeys(private_pem="another-private-half", public_raw="p", subject="s")

    marks = [account_mark(keys, user_id) for user_id in range(1, 200)]

    assert account_mark(keys, 1) == marks[0]
    assert len(set(marks)) == len(marks)
    # Numbers are few: without the instance's own secret, each could be tried in turn.
    assert account_mark(other_instance, 1) not in marks
    assert {len(mark) for mark in marks} == {22}
