"""What comes from outside takes a bounded place: a body, a file, a line of the log, a cookie, an image."""
import json
import logging
import re
import sys
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.routing import iter_route_contexts

import main
from constants.auth import COOKIE_NAME
from constants.uploads import (
    LARGE_UPLOAD_PATHS,
    MAX_BODY_BYTES,
    OPEN_PATHS,
    OPEN_ROUTE_BODY_BYTES,
)
from core import http_client
from core.logging_config import JSONFormatter
from core.rate_limit import limiter
from core.url_safety import is_private_address
from services.portal import image_cache
from tests._portal_profile_helpers import PORTAL_COOKIE, make_portal_user, portal_token
from tests._session_tokens import session_token

PICTURE = b"\xff\xd8\xff" + b"x" * 97
IMAGE = "https://image.tmdb.org/t/p/w500/test.jpg"


@pytest.fixture(autouse=True)
def _no_limit():
    limiter.enabled = False
    yield
    limiter.enabled = True


async def test_a_body_larger_than_any_page_sends_is_refused_whoever_sends_it(client, admin_user):
    client.cookies.set(COOKIE_NAME, session_token("admin", "admin"))
    answer = await client.post("/api/settings/dashboard", content=b"x" * (MAX_BODY_BYTES + 1))
    assert answer.status_code == 413
    # Refused by the route, hence with what every answer carries.
    assert answer.headers["x-content-type-options"] == "nosniff"


# The longest text each field takes, every character written in twelve as a script may, and what it is
# answered: a name nobody has, no media server to ask, nobody signed in.
_LONGEST = {
    "/api/auth/login": ({"username": "\U0001f600" * 100, "password": "\U0001f600" * 500}, 401),
    "/api/auth/portal-login": ({"username": "\U0001f600" * 100, "password": "\U0001f600" * 500}, 503),
    "/api/auth/logout": ({"endpoint": "\U0001f600" * 4096}, 200),
}


async def _in_pieces(body: bytes):
    """Without a word on its size, as some proxies pass it on."""
    yield body


async def test_a_route_open_to_all_takes_what_its_page_sends_and_little_more(client):
    """A new route that answers a visitor has its limit too."""
    open_to_all = set()
    for route in iter_route_contexts(main.app.routes):
        path = re.sub(r"\{[^}]*\}", "1", route.path or "")
        for method in set(getattr(route, "methods", None) or ()) - {"GET", "HEAD", "OPTIONS"}:
            if (await client.request(method, path, json={"unknown": 1})).status_code != 401:
                open_to_all.add(path)
    assert open_to_all == OPEN_PATHS
    # The last one stops reading by itself, and answers whatever it was sent.
    assert _LONGEST.keys() == OPEN_PATHS - {"/api/csp-violation-report"}

    client.headers["content-type"] = "application/json"
    many = json.dumps({f"k{n}": 1 for n in range(OPEN_ROUTE_BODY_BYTES // 8)}).encode()
    for path, (longest, status) in _LONGEST.items():
        for sent in (lambda body: body, _in_pieces):
            assert (await client.post(path, content=sent(many))).status_code == 413
            assert (await client.post(path, content=sent(json.dumps(longest).encode()))).status_code == status


async def test_a_page_is_given_whatever_a_proxy_says_of_the_request(client):
    assert (await client.request("GET", "/api/health", content=_in_pieces(b""))).status_code == 200
    # And a little is left to the routes, one that does not exist here.
    assert (await client.post("/api/nowhere", json={})).status_code == 404


async def test_a_photo_of_its_full_size_is_still_received(client, db_session):
    await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    # Large enough for the limit of an ordinary body, refused for what it is.
    photo = {"file": ("test.png", b"\x89PNG" + b"x" * (MAX_BODY_BYTES - 100), "image/png")}
    answer = await client.post("/api/portal/profiles/me/avatar", files=photo)
    assert answer.status_code == 400, answer.text


async def _send_a_large_file(client, path: str, *, says_its_size: bool = True) -> tuple[httpx.Response, int]:
    """The answer, and how much of the file was read for it. A browser says its size."""
    read = []

    async def body():
        for _ in range(8):
            read.append(1024 * 1024)
            yield b"x" * read[-1]

    size = {"content-length": str(8 * 1024 * 1024)} if says_its_size else {}
    answer = await client.post(path, content=body(), headers={"content-type": "multipart/form-data; boundary=b"} | size)
    return answer, sum(read)


@pytest.mark.parametrize("path", sorted(LARGE_UPLOAD_PATHS))
@pytest.mark.parametrize("who", ["nobody", "a made-up cookie", "a session that ran out", "a member", "a member at the other door"])
async def test_a_large_file_is_not_even_read_from_anybody_but_an_administrator(client, db_session, admin_user, path, who):
    await make_portal_user(db_session, username="alice")
    cookie = {
        "a made-up cookie": (COOKIE_NAME, "made-up"),
        "a session that ran out": (COOKIE_NAME, session_token("admin", "admin", lasts=-10)),
        "a member": (PORTAL_COOKIE, portal_token("alice")),
        "a member at the other door": (COOKIE_NAME, portal_token("alice")),
    }.get(who)
    if cookie:
        client.cookies.set(*cookie)

    answer, read = await _send_a_large_file(client, path)

    # The reason the page needs to open the sign-in again, whatever the size of the file.
    assert (answer.status_code, answer.json()["detail"]) == (401, "not_authenticated")
    assert read == 0


@pytest.mark.parametrize("path", ["/api/portal/requests", "/api/portal/profiles/me/avatar", "/api/settings/dashboard"])
@pytest.mark.parametrize("says_its_size", [True, False])
async def test_more_than_a_little_is_only_read_from_somebody_signed_in(client, db_session, admin_user, path, says_its_size):
    await make_portal_user(db_session, username="alice")
    for ran_out in (None, session_token("alice", "portal", lasts=-10)):
        if ran_out:
            client.cookies.set(PORTAL_COOKIE, ran_out)
        answer, read = await _send_a_large_file(client, path, says_its_size=says_its_size)
        assert (answer.status_code, answer.json()["detail"], read) == (401, "not_authenticated", 0)

    for cookie, token in ((PORTAL_COOKIE, portal_token("alice")), (COOKIE_NAME, session_token("admin", "admin"))):
        client.cookies.delete(PORTAL_COOKIE)
        client.cookies.set(cookie, token)
        # Received: the route itself says what it makes of it, and of whom.
        answer, read = await _send_a_large_file(client, path, says_its_size=says_its_size)
        assert read or answer.status_code == 413, answer.text


@pytest.mark.parametrize(("in_the_way", "refusal"), [
    ("no token of the page", (403, "csrf_token_invalid")), ("the server starts", (503, "starting")),
])
async def test_a_large_file_is_refused_for_the_reason_there_is(client, admin_user, monkeypatch, in_the_way, refusal):
    client.cookies.set(COOKIE_NAME, session_token("admin", "admin"))
    if in_the_way == "the server starts":
        monkeypatch.setattr(main, "is_db_ready", lambda: False)
    else:
        del client.headers["X-CSRF-Token"]
    answer, _ = await _send_a_large_file(client, "/api/portal/profiles/me/avatar")
    assert (answer.status_code, answer.json()["detail"]) == refusal


@pytest.mark.parametrize("path", sorted(LARGE_UPLOAD_PATHS))
async def test_an_administrator_still_sends_one(client, admin_user, path):
    client.cookies.set(COOKIE_NAME, session_token("admin", "admin"))
    answer = await client.post(path, files={"file": ("test.png", b"x" * (MAX_BODY_BYTES + 1), "image/png")})
    # Read whole, then refused for what it is.
    assert answer.status_code == 400, answer.text


async def test_the_client_for_the_outside_keeps_no_cookie(monkeypatch):
    monkeypatch.setattr(http_client, "make_safe_external_transport", lambda **_: httpx.MockTransport(
        lambda _: httpx.Response(200, headers=[("set-cookie", f"c{n}=1; Domain=push.example.net") for n in range(50)]),
    ))
    await http_client.init_clients()
    try:
        client = http_client.get_external_client()
        await client.get("https://push.example.net/box")
        assert len(client.cookies.jar) == 0
    finally:
        await http_client.close_clients()


@pytest.mark.parametrize(("address", "is_private"), [
    ("100.64.0.1", True), ("::ffff:100.64.0.1", True), ("fec0::1", True), ("224.0.0.1", True), ("240.0.0.1", True),
    ("8.8.8.8", False), ("2606:4700:4700::1111", False),
])
def test_only_a_public_address_is_public(address, is_private):
    assert is_private_address(address) is is_private


def test_a_line_of_the_log_has_an_end():
    record = logging.LogRecord("test", logging.INFO, "", 0, "x" * 1_000_000, None, None)
    line = JSONFormatter().format(record)
    assert len(line) < 21_000
    assert "1000000 characters" in json.loads(line)["msg"]


def test_a_long_trace_keeps_the_end_that_names_the_error():
    try:
        try:
            raise ValueError("x" * 30_000)
        except ValueError as exc:
            raise KeyError("the missing key") from exc
    except KeyError:
        record = logging.LogRecord("test", logging.ERROR, "", 0, "failed", None, sys.exc_info())
    kept = json.loads(JSONFormatter().format(record))["exception"]
    assert len(kept) < 21_000
    assert kept.startswith("Traceback (most recent call last)")
    assert kept.endswith("KeyError: 'the missing key'")


@pytest.mark.parametrize(("logger", "line", "args"), [
    ("uvicorn.access", '%s - "%s %s HTTP/%s" %d', ("127.0.0.1:1", "GET", "/?" + "a" * 50_000, "1.1", 200)),
    ("uvicorn.error", '%s - "WebSocket %s" %d', ("127.0.0.1:1", "/?" + "a" * 50_000, 200)),
])
def test_a_line_of_the_console_has_an_end_too(caplog, logger, line, args):
    """uvicorn writes the address there as it was asked, for a page as for the chat."""
    with caplog.at_level("INFO", logger=logger):
        logging.getLogger(logger).info(line, *args)
    [written] = [record.getMessage() for record in caplog.records if record.name == logger]
    assert len(written) < 400
    assert written.startswith("127.0.0.1:1 - ") and written.endswith("200")


@pytest.mark.parametrize("text", ["content-type", "origin"])
async def test_what_a_visitor_writes_there_is_short(client, caplog, monkeypatch, text):
    monkeypatch.setattr("core.csrf_middleware._last_origin_mismatch_log", float("-inf"))
    path = "/api/csp-violation-report" if text == "content-type" else "/api/auth/login"
    long = "a" * 5_000 if text == "content-type" else "https://" + "a" * 5_000 + ".example"
    with caplog.at_level("INFO"):
        await client.post(path, content=b"{}", headers={text: long})
    written = [r.getMessage() for r in caplog.records if "a" * 50 in r.getMessage()]
    assert written
    assert max(map(len, written)) < 600


@pytest.fixture
def images(monkeypatch, tmp_path):
    """The cache in a folder of its own, and what was asked of the source."""
    asked = []

    class Source:
        async def get(self, url, **_):
            asked.append(url)
            return httpx.Response(200, content=PICTURE, headers={"content-type": "image/jpeg"})

    monkeypatch.setattr(image_cache, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(image_cache, "get_external_client", Source)
    monkeypatch.setattr(image_cache, "_measured", (float("-inf"), 0))
    monkeypatch.setattr(image_cache, "_enabled", True)
    return asked, tmp_path


async def test_an_image_is_kept_once_whatever_follows_its_address(images):
    asked, folder = images
    for end in ("", "?n=1", "?n=2"):
        assert (await image_cache.fetch_or_serve(IMAGE + end))[0] == PICTURE
    assert (asked, len(list(folder.iterdir()))) == ([IMAGE], 1)


@pytest.mark.parametrize("setting", [{"_enabled": False}, {"MAX_CACHE_BYTES": 0}])
async def test_an_image_is_passed_on_without_being_kept(images, monkeypatch, setting):
    """The setting is off, or the cache is full."""
    for name, value in setting.items():
        monkeypatch.setattr(image_cache, name, value)
    _, folder = images
    assert (await image_cache.fetch_or_serve(IMAGE))[0] == PICTURE
    assert list(folder.iterdir()) == []


async def test_the_genres_of_a_list_are_few_and_short(client, db_session):
    """Whoever opens the list gets them."""
    await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    made = await client.post("/api/portal/lists", json={"name": "Test", "privacy": "private", "genres": ["a" * 5_000] * 30})
    genres = (await client.get(f"/api/portal/lists/{made.json()['id']}")).json()["genres"]
    assert (len(genres), {len(genre) for genre in genres}) == (20, {60})


@pytest.mark.parametrize(("poster", "status", "is_kept"), [
    (IMAGE, 200, True), ("https://example.net/poster.jpg", 200, False), ("javascript:alert(1)", 200, False),
    ("https://image.tmdb.org/" + "a" * 500, 422, False),
])
async def test_the_poster_of_an_event_is_the_address_of_an_image(client, db_session, poster, status, is_kept):
    await make_portal_user(db_session, username="alice")
    client.cookies.set(PORTAL_COOKIE, portal_token("alice"))
    answer = await client.post("/api/portal/events/rooms", json={
        "title": "Test", "kind": "public", "max_participants": 10,
        "scheduled_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        "tmdb_ids": [{"tmdb_id": 11, "media_type": "movie", "title": "Test Movie", "poster_url": poster}],
    })
    assert answer.status_code == status, answer.text
    assert (poster in answer.text) is is_kept
