"""Signing out closes the sign-in of this browser for good: its cookies open nothing any more,
copies included, and the other devices of the account stay signed in."""
import re
import time
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.routing import iter_route_contexts
from httpx import ASGITransport
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

import api.auth._cookies as cookies
import main
from api.auth import get_current_user
from api.portal.deps import get_current_profile, get_profile_even_closed
from core.security import decode_access_token
from models.closed_session import ClosedSession
from models.portal.profile import UserProfile
from models.user import User
from services.auth_sessions import close_sessions
from services.security import create_block
from tests._session_tokens import session_claims, session_token
from tests._signin_media_server_helpers import (
    ADMIN_PASSWORD,
    WRONG,
    accepted,
    add_member,
    media_server,
    sign_in,
)

pytestmark = pytest.mark.asyncio

ADMIN_ME, PORTAL_ME, LOGOUT = "/api/auth/me", "/api/portal/auth/me", "/api/auth/logout"
COOKIES = {"admin": "mk_token", "portal": "rq_token"}


async def _ask(client, token: str, scope: str = "portal", url: str | None = None, method: str = "GET") -> httpx.Response:
    """As another device holding this cookie alone."""
    client.cookies.clear()
    client.cookies.set(COOKIES[scope], token)
    client.cookies.set("mk_csrf", client.headers["X-CSRF-Token"])
    answer = await client.request(method, url or (ADMIN_ME if scope == "admin" else PORTAL_ME))
    client.cookies.clear()
    return answer


async def _admin_signs_in(client) -> dict[str, str]:
    """The two cookies of a new sign-in."""
    client.cookies.clear()
    answer = await sign_in(client, "admin", ADMIN_PASSWORD)
    assert answer.status_code == 200, answer.text
    return {scope: answer.cookies[name] for scope, name in COOKIES.items()}


def _emptied(answer: httpx.Response) -> set[str]:
    """The cookies this answer takes back from the browser."""
    return {
        line.split("=")[0] for line in answer.headers.get_list("set-cookie") if re.match(r'\w+="";', line)
    }


async def _signs_out(client, tokens: dict[str, str]) -> httpx.Response:
    for scope, token in tokens.items():
        client.cookies.set(COOKIES[scope], token)
    client.cookies.set("mk_csrf", client.headers["X-CSRF-Token"])
    return await client.post(LOGOUT)


async def test_signing_out_closes_every_copy_and_no_other_device(client, admin_user):
    phone, computer = await _admin_signs_in(client), await _admin_signs_in(client)

    assert (await _signs_out(client, phone)).json()["success"] is True

    for scope, token in phone.items():
        refused = await _ask(client, token, scope)
        assert (refused.status_code, refused.json()["detail"]) == (401, "session_revoked")
        assert (await _ask(client, computer[scope], scope)).status_code == 200


async def test_the_two_cookies_of_an_admin_are_one_sign_in(client, admin_user):
    """Copied alone, one of them is closed by the other."""
    tokens = await _admin_signs_in(client)
    await _signs_out(client, {"admin": tokens["admin"]})
    assert (await _ask(client, tokens["portal"])).status_code == 401


async def test_a_database_that_fails_leaves_the_browser_signed_in(client, db_session):
    """The page then says that the sign-out did not go through."""
    await add_member(db_session, "alice")
    token = session_token("alice", "portal")
    client.cookies.set("rq_token", token)
    broken = AsyncMock(side_effect=OperationalError("INSERT", {}, Exception("database is down")))
    with patch.object(cookies, "close_sessions", new=broken):
        async with httpx.AsyncClient(
            transport=ASGITransport(app=main.app, raise_app_exceptions=False), base_url="http://test",
            headers=client.headers, cookies=dict(client.cookies),
        ) as browser:
            answer = await browser.post(LOGOUT)

    broken.assert_awaited_once()
    assert (answer.status_code, _emptied(answer)) == (500, set())
    assert (await _ask(client, token)).status_code == 200


@pytest.mark.parametrize("left_behind", [{"lasts": -60}, {"iat": time.time() + 3600}], ids=["expired", "clock back"])
async def test_a_cookie_past_its_dates_closes_the_copy_renewed_elsewhere(client, db_session, left_behind):
    await add_member(db_session, "alice")
    copy = session_token("alice", "portal", sid="one-sign-in")
    assert (await _ask(client, copy)).status_code == 200

    await _signs_out(client, {"portal": session_token("alice", "portal", sid="one-sign-in", **left_behind)})

    assert (await _ask(client, copy)).status_code == 401


async def test_signing_out_twice_is_no_error(client, db_session):
    await add_member(db_session, "alice")
    token = session_token("alice", "portal")
    assert [(await _signs_out(client, {"portal": token})).status_code for _ in range(2)] == [200, 200]
    assert len((await db_session.scalars(select(ClosedSession))).all()) == 1


async def test_a_visitor_or_a_forged_cookie_closes_nothing(client, db_session):
    assert (await client.post(LOGOUT)).status_code == 200
    header, _, signature = session_token("alice", "portal").split(".")
    theirs = session_token("alice", "portal", sid="somebody-s").split(".")[1]
    await _signs_out(client, {"portal": f"{header}.{theirs}.{signature}"})
    assert (await db_session.scalars(select(ClosedSession))).all() == []


async def test_a_closed_sign_in_is_remembered_past_the_end_of_its_last_cookie(db_session):
    """A clock put back a few days must not bring a cookie back to life."""
    now = datetime.now(UTC)
    db_session.add_all([
        ClosedSession(sid="long-gone", expires_at=now - timedelta(minutes=1)),
        ClosedSession(sid="not-yet", expires_at=now + timedelta(minutes=1)),
    ])
    await db_session.commit()

    lasts = timedelta(days=30)
    await close_sessions(
        db_session, session_token("alice", "portal", sid="short"), None,
        session_token("alice", "portal", sid="long", lasts=lasts.total_seconds()),
    )
    await db_session.commit()

    ends = {row.sid: row.expires_at.replace(tzinfo=UTC) - now for row in await db_session.scalars(select(ClosedSession))}
    assert ends.keys() == {"not-yet", "short", "long"}
    assert ends["short"] >= timedelta(hours=1, days=7) - timedelta(seconds=5)
    assert ends["long"] >= lasts + timedelta(days=7) - timedelta(seconds=5)


async def test_a_renewed_cookie_stays_the_same_sign_in(client, admin_user):
    """Renewed with a new number or a new date, a copy would outlive the sign-out."""
    copy = session_token("admin", "admin", iat=time.time() - 1800, lasts=60)

    renewed = (await _ask(client, copy, "admin")).cookies["mk_token"]

    before, after = decode_access_token(copy), decode_access_token(renewed)
    assert after["exp"] > before["exp"] + 3000
    assert {**after, "exp": 0} == {**before, "exp": 0}
    await _signs_out(client, {"admin": copy})
    assert (await _ask(client, renewed, "admin")).status_code == 401


async def test_the_portal_side_an_admin_opens_later_is_the_same_sign_in(client, admin_user):
    session = session_claims("admin", "admin", lasts=600)
    token = session_token("admin", "admin", **{key: session[key] for key in ("sid", "iat", "exp")})

    entered = await _ask(client, token, "admin", "/api/portal/admin/requests/enter", "POST")

    portal = decode_access_token(entered.cookies["rq_token"])
    assert portal == {**decode_access_token(token), "scope": "portal"}
    [line] = [line for line in entered.headers.get_list("set-cookie") if line.startswith("rq_token=")]
    assert 590 <= int(re.search(r"Max-Age=(\d+)", line)[1]) <= 600


# Every way in


def _asked_of(route) -> str | None:
    """The side whose session a route asks for."""
    def calls(dependant):
        for sub in dependant.dependencies:
            yield sub.call
            yield from calls(sub)

    used = set(calls(route.dependant))
    if get_current_user in used:
        return "admin"
    return "portal" if used & {get_current_profile, get_profile_even_closed} else None


# What no session dependency guards. The pictures and the chat read the cookies themselves,
# and have their own test below; the others answer anybody.
_NOT_GUARDED = {
    "/api/changelog/current", "/api/emby/image/{item_id}", "/api/emby/user-image/{user_id}", "/api/health",
    "/api/img", "/api/onboarding/status", "/api/portal/changelog/current", "/api/portal/chat/ws/{room_id}",
    "/api/portal/maintenance", "/api/auth/login", "/api/auth/logout", "/api/auth/portal-login",
    "/api/csp-violation-report",
}


async def test_a_closed_session_opens_no_route(client, admin_user, db_session):
    """All of them, one forgotten by a new route included."""
    db_session.add(UserProfile(user_id=admin_user.id, display_name="Admin", role="admin", account_active=True))
    await db_session.commit()
    tokens = {scope: session_token("admin", scope, sid="closed") for scope in COOKIES}
    assert [(await _ask(client, token, scope)).status_code for scope, token in tokens.items()] == [200, 200]
    await close_sessions(db_session, tokens["admin"])
    await db_session.commit()

    open_to_all, still_open, asked = set(), [], 0
    for route in iter_route_contexts(main.app.routes):
        if getattr(route, "dependant", None) is None:
            continue  # the pages and files of the interface
        scope = _asked_of(route)
        if scope is None:
            open_to_all.add(route.path)
            continue
        for method in route.methods:
            answer = await _ask(client, tokens[scope], scope, re.sub(r"\{[^}]*\}", "1", route.path), method)
            asked += 1
            if (answer.status_code, answer.json().get("detail")) != (401, "session_revoked"):
                still_open.append(f"{method} {route.path}: {answer.status_code}")
    assert still_open == []
    assert asked > 400
    assert open_to_all == _NOT_GUARDED


@pytest.mark.parametrize("path", ["/api/emby/image/1", "/api/emby/user-image/1"])
async def test_a_closed_session_loads_no_picture_and_hides_no_good_one(client, admin_user, db_session, path):
    await add_member(db_session, "alice")
    closed, good = session_token("admin", "admin"), session_token("alice", "portal")
    await close_sessions(db_session, closed)
    await db_session.commit()

    with patch("api.core_routes.proxy_image", new=AsyncMock(return_value=(b"img", "image/jpeg"))), \
         patch("api.core_routes.proxy_user_image", new=AsyncMock(return_value=(b"img", "image/jpeg"))):
        assert (await _ask(client, closed, "admin", path)).status_code == 401
        client.cookies.set("mk_token", closed)
        client.cookies.set("rq_token", good)
        assert (await client.get(path)).status_code == 200


# The account behind the cookie


async def test_an_account_made_again_under_the_same_name_is_not_the_former_one(client, db_session):
    former = await add_member(db_session, "alice")
    phone = session_token("alice", "portal")
    await add_member(db_session, "bob")  # SQLite gives the last number again.
    await db_session.delete(await db_session.get(User, former.id))
    await db_session.commit()
    await add_member(db_session, "alice")

    refused = await _ask(client, phone)

    assert (refused.status_code, refused.json()["detail"]) == (401, "user_not_found")
    assert (await _ask(client, session_token("alice", "portal"))).status_code == 200


async def test_a_number_given_to_somebody_else_opens_nothing_of_theirs(client, db_session):
    """As in a database put back in time."""
    bob = await add_member(db_session, "bob")
    assert (await _ask(client, session_token("alice", "portal", uid=bob.id))).status_code == 401


# Signing in replaces what the browser held


@pytest.mark.parametrize(("route", "left"), [("login", {"mk_token"}), ("portal-login", {"mk_token", "rq_token"})])
async def test_an_admin_who_signs_in_closes_what_this_browser_held(client, admin_user, db_session, route, left):
    await add_member(db_session, "alice")
    held = {"portal": session_token("alice", "portal"), "admin": session_token("admin", "admin")}
    for scope, token in held.items():
        client.cookies.set(COOKIES[scope], token)

    answer = await client.post(f"/api/auth/{route}", json={"username": "admin", "password": ADMIN_PASSWORD})

    assert answer.status_code == 200
    assert {name for name in COOKIES.values() if answer.cookies.get(name)} == left
    assert _emptied(answer) == set(COOKIES.values()) - left
    assert [(await _ask(client, token, scope)).status_code for scope, token in held.items()] == [401, 401]


async def test_a_member_who_signs_in_closes_the_backoffice_this_browser_held(client, admin_user, db_session):
    await add_member(db_session, emby_id="emby-id-a")
    held = await _admin_signs_in(client)
    for scope, token in held.items():
        client.cookies.set(COOKIES[scope], token)

    with media_server(accepted()):
        answer = await sign_in(client, password="any")

    assert (answer.status_code, _emptied(answer)) == (200, {"mk_token"})
    assert (await _ask(client, answer.cookies["rq_token"])).status_code == 200
    assert [(await _ask(client, token, scope)).status_code for scope, token in held.items()] == [401, 401]


@pytest.mark.parametrize("why", ["password", "blocked", "maintenance"])
async def test_a_refused_sign_in_closes_nothing(client, admin_user, db_session, why):
    await add_member(db_session, emby_id="emby-id-a")
    await add_member(db_session, "alice")
    held = session_token("alice", "portal")
    client.cookies.set("rq_token", held)
    if why == "blocked":
        await create_block(db_session, admin_id=None, ip=None, username="member-a", scope="portal", permanent=True)

    with media_server(accepted() if why != "password" else httpx.Response(401)), \
         patch("api.auth.login.is_maintenance_enabled", new=AsyncMock(return_value=why == "maintenance")):
        refused = await sign_in(client, password=WRONG)

    assert refused.status_code == {"password": 401, "blocked": 429, "maintenance": 403}[why]
    assert _emptied(refused) == set()
    assert (await _ask(client, held)).status_code == 200


# A closed cookie and the calls of its owner


@pytest.mark.parametrize(("sent", "code"), [
    ({"json": {"up_to": 1}}, 401),
    ({"json": {"up_to": 1}, "headers": {"X-CSRF-Token": "of another browser"}}, 403),
    ({"content": "{", "headers": {"Content-Type": "application/json"}}, 422),
], ids=["closed", "no CSRF token", "unreadable"])
async def test_a_closed_cookie_never_uses_up_the_calls_of_its_owner(client, db_session, sent, code):
    """Refused for its session or before anybody reads it, whoever keeps it is held back like any
    stranger, and nobody signed in there is."""
    await add_member(db_session, "alice")
    closed, good = session_token("alice", "portal"), session_token("alice", "portal")
    await close_sessions(db_session, closed)
    await db_session.commit()

    async def mark_read(token: str, **call) -> int:
        client.cookies.set("rq_token", token)
        client.cookies.set("mk_csrf", client.headers["X-CSRF-Token"])
        return (await client.post("/api/portal/chat/mark-read", **call)).status_code

    assert [await mark_read(closed, **sent) for _ in range(130)] == [code] * 120 + [429] * 10
    assert await mark_read(good, json={"up_to": 1}) == 200


@pytest.mark.parametrize(("scope", "url", "fits", "code"), [
    ("portal", "/api/portal/chat/mark-read", {"up_to": 1}, 200),
    ("admin", "/api/auth/change-password", {
        "current_password": ADMIN_PASSWORD, "new_password": "NewPassword123!", "confirm_password": "OtherPassword123!",
    }, 400),
])
async def test_somebody_uses_up_their_own_calls_once_known(client, db_session, monkeypatch, scope, url, fits, code):
    """Wherever they call from: another address would give them as many again."""
    monkeypatch.setenv("MK_ADMIN_USERS", "alice,bob")
    for name in ("alice", "bob"):
        await add_member(db_session, name)

    async def call(name: str, body: dict | list, address: str) -> int:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=main.app, client=(address, 1)), base_url="http://test", headers=client.headers,
            cookies={COOKIES[scope]: session_token(name, scope), "mk_csrf": client.headers["X-CSRF-Token"]},
        ) as http:
            return (await http.post(url, json=body)).status_code

    assert {await call("alice", [], "192.0.2.10") for _ in range(120)} == {422}
    assert await call("alice", fits, "192.0.2.20") == 429
    assert await call("bob", fits, "192.0.2.10") == code
