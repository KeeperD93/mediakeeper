"""How long somebody stays signed in: 90 days since their last visit with "Remember me", an hour
without activity otherwise. A session in use only ever sees its end move."""
import re
import time
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from api.auth._cookies import RENEWED_BY
from core.security import decode_access_token
from models.closed_session import ClosedSession
from models.portal.profile import UserProfile
from services.auth_sessions import close_sessions
from tests._session_tokens import session_token
from tests._signin_media_server_helpers import (
    ADMIN_PASSWORD,
    accepted,
    add_member,
    media_server,
)
from tests.conftest import BACKEND_ROOT

HOUR, DAY = 3600, 86400
LONG, SHORT = 90 * DAY, HOUR
ADMIN_ME, PORTAL_ME, BELL = "/api/auth/me", "/api/portal/auth/me", "/api/portal/notifications/count"
pytestmark = pytest.mark.asyncio


def _cookies(answer) -> dict[str, tuple[str, int]]:
    """What the browser is given: each cookie, and how long it keeps it."""
    given = {}
    for line in answer.headers.get_list("set-cookie"):
        name, value = re.match(r'(\w+)="?([^";]*)', line).groups()
        given[name] = (value, int(re.search(r"Max-Age=(\d+)", line)[1]))
    return given


def _given_ago(name: str, scope: str, ago: float, *, remember: bool, **claims) -> str:
    """The cookie a visit left ``ago`` seconds ago."""
    lasts = (LONG if remember else SHORT) - ago
    return session_token(name, scope, remember=remember, iat=time.time() - ago, lasts=lasts, **claims)


def _about(seconds: float, expected: float) -> bool:
    return expected - 10 <= seconds <= expected + 1


@pytest.fixture
async def alice(db_session):
    return await add_member(db_session, "alice", emby_id="emby-alice")


# Signing in


@pytest.mark.parametrize(("asked", "lasts"), [({"remember": True}, LONG), ({"remember": False}, SHORT), ({}, SHORT)])
@pytest.mark.parametrize("way_in", ["login", "portal-login", "member"])
async def test_the_box_says_how_long_the_sign_in_lasts(client, admin_user, alice, way_in, asked, lasts):
    """Left out, as a script does, it stays short."""
    who = {"username": "alice", "password": "any"} if way_in == "member" else {"username": "admin", "password": ADMIN_PASSWORD}
    with media_server(accepted("alice", "emby-alice")):
        answer = await client.post(f"/api/auth/{'login' if way_in == 'login' else 'portal-login'}", json=who | asked)

    assert answer.status_code == 200, answer.text
    given = {name: cookie for name, cookie in _cookies(answer).items() if cookie[0]}
    sessions = given.keys() - {"mk_csrf"}
    assert sessions == {"login": {"mk_token"}, "portal-login": {"mk_token", "rq_token"}, "member": {"rq_token"}}[way_in]
    for name in sessions:
        token, kept = given[name]
        claims = decode_access_token(token)
        assert claims["remember"] is asked.get("remember", False)
        assert _about(claims["exp"] - time.time(), lasts)
        assert _about(kept, lasts)
    # Without it no form could be sent: it is there as long as the longest of them.
    assert given["mk_csrf"][1] == LONG


async def test_a_new_password_keeps_the_choice_made_at_the_sign_in(client, admin_user):
    client.cookies.set("mk_token", _given_ago("admin", "admin", 2 * DAY, remember=True))
    answer = await client.post("/api/auth/change-password", json={
        "current_password": ADMIN_PASSWORD, "new_password": "BrandNewPassw0rd!", "confirm_password": "BrandNewPassw0rd!",
    })
    assert answer.status_code == 200
    token, kept = _cookies(answer)["mk_token"]
    assert (decode_access_token(token)["remember"], _about(kept, LONG)) == (True, True)


# Visiting


# Where an open page asks for each of them again by itself.
ASKED_AGAIN_IN = {
    ADMIN_ME: "composables/useAuth.js",
    PORTAL_ME: "composables/portal/usePortalAuth.js",
    BELL: "composables/portal/useNotifications.js",
    "/api/portal/events/rooms": "composables/portal/useRooms.js",
    "/api/watchlist/scan/status": "composables/useSidebarCounters.js",
}


def test_the_open_pages_ask_for_what_renews_a_session():
    """Renamed on one side alone, a page left open would be signed out after an hour."""
    pages = BACKEND_ROOT.parent / "frontend" / "src"
    assert ASKED_AGAIN_IN.keys() == RENEWED_BY
    assert [url for url, file in ASKED_AGAIN_IN.items() if f"'{url}'" not in (pages / file).read_text(encoding="utf-8")] == []


@pytest.mark.parametrize("url", sorted(ASKED_AGAIN_IN))
async def test_what_an_open_page_asks_for_renews_its_session(client, admin_user, alice, url):
    name, scope, cookie = ("alice", "portal", "rq_token") if url.startswith("/api/portal/") else ("admin", "admin", "mk_token")
    client.cookies.set(cookie, _given_ago(name, scope, 30 * DAY, remember=True))
    answer = await client.get(url)
    assert answer.status_code == 200
    assert _about(_cookies(answer)[cookie][1], LONG)


@pytest.mark.parametrize(("method", "url", "body"), [
    ("GET", "/api/portal/notifications", None),
    ("GET", "/api/portal/profiles/me", None),
    ("POST", "/api/portal/chat/mark-read", {"up_to": 1}),
    ("POST", "/api/portal/events/rooms", {}),  # the address of one that does, to write
])
async def test_an_answer_that_may_take_its_time_gives_no_cookie(client, alice, method, url, body):
    """Somebody else may have signed in on this browser before it arrives."""
    client.cookies.set("rq_token", _given_ago("alice", "portal", 30 * DAY, remember=True))
    client.cookies.set("mk_csrf", client.headers["X-CSRF-Token"])
    answer = await client.request(method, url, json=body)
    assert (answer.status_code, _cookies(answer)) == (422 if body == {} else 200, {})


@pytest.mark.parametrize(("remember", "ago"), [(True, 89 * DAY), (True, DAY + 60), (False, 59 * 60), (False, 301)])
async def test_a_visit_moves_the_end_of_the_session_and_nothing_else(client, alice, remember, ago):
    """On the 89th day, for 90 more."""
    before = _given_ago("alice", "portal", ago, remember=remember)
    client.cookies.set("rq_token", before)

    answer = await client.get(BELL)

    assert answer.status_code == 200
    given = _cookies(answer)
    token, kept = given["rq_token"]
    was, now = decode_access_token(before), decode_access_token(token)
    lasts = LONG if remember else SHORT
    assert answer.headers["cache-control"] == "no-store"
    assert _about(now["exp"] - time.time(), lasts) and _about(kept, lasts)
    assert {**now, "exp": 0} == {**was, "exp": 0}
    assert given["mk_csrf"][1] == LONG
    client.cookies.clear()
    client.cookies.set("rq_token", token)
    assert (await client.get(BELL)).status_code == 200


@pytest.mark.parametrize(("remember", "ago"), [(True, DAY - 60), (True, 0), (False, 240)])
async def test_a_visit_soon_after_the_last_one_leaves_the_cookies_alone(client, alice, remember, ago):
    client.cookies.set("rq_token", _given_ago("alice", "portal", ago, remember=remember))
    answer = await client.get(BELL)
    assert (answer.status_code, _cookies(answer)) == (200, {})


@pytest.mark.parametrize(("remember", "ago"), [(True, 91 * DAY), (False, 61 * 60)])
async def test_a_session_left_too_long_is_over(client, alice, remember, ago):
    client.cookies.set("rq_token", _given_ago("alice", "portal", ago, remember=remember))
    answer = await client.get(PORTAL_ME)
    assert (answer.status_code, _cookies(answer)) == (401, {})


@pytest.mark.parametrize(("asked", "scope"), [(ADMIN_ME, "admin"), (PORTAL_ME, "portal")])
async def test_both_sides_of_an_admin_are_renewed_together(client, admin_user, db_session, asked, scope):
    """One side alone in use for months must not let the other one end."""
    db_session.add(UserProfile(user_id=admin_user.id, display_name="Admin", role="admin", account_active=True))
    await db_session.commit()
    for name, side in (("mk_token", "admin"), ("rq_token", "portal")):
        client.cookies.set(name, _given_ago("admin", side, 30 * DAY, remember=True, sid="one"))

    given = _cookies(await client.get(asked))

    assert {name: decode_access_token(token)["scope"] for name, (token, _) in given.items() if name != "mk_csrf"} == {
        "mk_token": "admin", "rq_token": "portal",
    }


async def test_a_visit_renews_no_session_but_its_own(client, admin_user, alice):
    """A cookie of another sign-in, or one that is over, waits for a visit of its own side."""
    for other in (
        _given_ago("admin", "admin", 30 * DAY, remember=True, sid="another"),
        _given_ago("admin", "admin", 91 * DAY, remember=True, sid="one"),
    ):
        client.cookies.clear()
        client.cookies.set("mk_token", other)
        client.cookies.set("rq_token", _given_ago("alice", "portal", 30 * DAY, remember=True, sid="one"))
        assert _cookies(await client.get(BELL)).keys() == {"rq_token", "mk_csrf"}


async def test_a_session_that_opens_nothing_is_not_renewed(client, alice, db_session):
    token = _given_ago("alice", "portal", 30 * DAY, remember=True)
    await close_sessions(db_session, token)
    await db_session.commit()
    client.cookies.set("rq_token", token)
    answer = await client.get(BELL)
    assert (answer.status_code, _cookies(answer)) == (401, {})


async def test_a_picture_or_a_refusal_waits_for_the_next_page(client, alice):
    """What answers with something else than JSON carries no cookie: the bell comes within 30 s."""
    client.cookies.set("rq_token", _given_ago("alice", "portal", 30 * DAY, remember=True))
    with patch("api.core_routes.proxy_image", new=AsyncMock(return_value=(b"img", "image/jpeg"))):
        assert _cookies(await client.get("/api/emby/image/1")) == {}
    assert "rq_token" in _cookies(await client.get(BELL))


async def test_a_sign_out_closes_what_a_visit_renewed(client, alice, db_session):
    """The row is kept past the end of the last cookie it closes, 90 days away."""
    copy = _given_ago("alice", "portal", 30 * DAY, remember=True)
    client.cookies.set("rq_token", copy)
    renewed = _cookies(await client.get(BELL))["rq_token"][0]
    client.cookies.clear()
    client.cookies.set("rq_token", copy)
    client.cookies.set("mk_csrf", client.headers["X-CSRF-Token"])
    assert (await client.post("/api/auth/logout")).status_code == 200

    client.cookies.clear()
    client.cookies.set("rq_token", renewed)
    assert (await client.get(PORTAL_ME)).status_code == 401
    [row] = await db_session.scalars(select(ClosedSession))
    assert row.expires_at.timestamp() > decode_access_token(renewed)["exp"]
