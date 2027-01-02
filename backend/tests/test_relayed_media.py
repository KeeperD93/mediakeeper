"""What MediaKeeper passes on from Emby and TMDB: real pictures, and videos for the trailers. The rest is
no picture at all, whatever the other server calls it."""
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from core import http_client
from services.emby import images
from services.portal import image_cache
from services.settings import set_settings_map
from tests._session_tokens import session_token

DRAWING = b'<svg xmlns="http://www.w3.org/2000/svg"><text y="20">Hello</text></svg>'
PAGE = b"<html><body>Hello</body></html>"
JPEG, PNG = b"\xff\xd8\xff\xe0 test", b"\x89PNG\r\n\x1a\n test"
WEBP, GIF, AVIF = b"RIFF\x10\x00\x00\x00WEBPVP8 ", b"GIF89a test", b"\x00\x00\x00\x1cftypavif\x00\x00\x00\x00"

# Each address, and its answer when there is no picture.
RELAYS = {
    "/api/emby/image/f1": 404, "/api/emby/image/f1?large=true": 404, "/api/emby/image/f1?type=Backdrop": 404,
    "/api/emby/user-image/u1": 204, "/api/emby/user-image/u1?large=true": 204,
    "/api/img?u=https://image.tmdb.org/t/p/w500/a.jpg": 404,
}


@pytest.fixture
async def member(client, db_session, make_user, monkeypatch, tmp_path):
    """Bob, signed in on the portal. ``member.receives``: what Emby and TMDB answer to anything."""
    await make_user("bob", role="viewer")
    await set_settings_map(db_session, {"emby.enabled": "true", "emby.url": "http://emby.test", "emby.api_key": "k"})
    client.cookies.set("rq_token", session_token("bob", "portal"))
    monkeypatch.setattr(image_cache, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(image_cache, "_enabled", True)
    images._reset_image_caches()

    def receives(content: bytes, announced: str | None, status: int = 200) -> None:
        headers = {} if announced is None else {"content-type": announced}
        source = httpx.MockTransport(lambda _: httpx.Response(status, content=content, headers=headers))
        for name in ("_internal_client", "_external_client", "_media_stream_client"):
            monkeypatch.setattr(http_client, name, httpx.AsyncClient(transport=source))

    client.receives = receives
    yield client
    images._reset_image_caches()


@pytest.mark.parametrize(("content", "announced"), [
    (DRAWING, "image/svg+xml"), (PAGE, "text/html; charset=utf-8"),
    # The words of the other server are not enough, nor are the bytes alone.
    (DRAWING, "image/jpeg"), (PAGE, None), (JPEG, "text/html"), (JPEG, "image/jpeg, text/html"), (b"", "image/png"),
])
@pytest.mark.parametrize("address", RELAYS)
async def test_what_is_not_a_picture_is_no_picture(member, tmp_path, address, content, announced):
    member.receives(content, announced)
    for _ in ("first", "second"):
        answer = await member.get(address)
        assert (answer.status_code, answer.headers.get("cache-control")) == (RELAYS[address], None)
        assert answer.content in (b"", b'{"detail":"image_not_available"}')
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("content", "announced", "told"), [
    (JPEG, "image/jpeg", "image/jpeg"), (PNG, "image/png", "image/png"), (WEBP, "image/webp", "image/webp"),
    (GIF, "image/gif", "image/gif"), (AVIF, "image/avif", "image/avif"),
    # Emby says nothing, or that it does not know; an older name; a type that the bytes contradict.
    (PNG, None, "image/png"), (JPEG, "application/octet-stream", "image/jpeg"), (JPEG, "image/jpg", "image/jpeg"),
    (PNG, "binary/octet-stream", "image/png"),
    (WEBP, "Image/JPEG; q=1", "image/webp"),
])
@pytest.mark.parametrize("address", RELAYS)
async def test_a_picture_is_passed_on_under_its_own_type(member, address, content, announced, told):
    member.receives(content, announced)
    for _ in ("first", "kept"):
        answer = await member.get(address)
        assert (answer.status_code, answer.content) == (200, content)
        assert (answer.headers["content-type"], answer.headers["x-content-type-options"]) == (told, "nosniff")


async def test_the_poster_stands_in_for_a_backdrop_that_is_no_picture(member, monkeypatch):
    def emby(request: httpx.Request) -> httpx.Response:
        is_backdrop = request.url.path.endswith("/Backdrop")
        return httpx.Response(200, content=DRAWING if is_backdrop else JPEG, headers={"content-type": "image/jpeg"})

    monkeypatch.setattr(http_client, "_internal_client", httpx.AsyncClient(transport=httpx.MockTransport(emby)))
    answer = await member.get("/api/emby/image/f1?type=Backdrop")
    assert (answer.status_code, answer.content) == (200, JPEG)


async def test_what_an_older_version_kept_without_a_look_is_asked_for_again(member):
    kept = image_cache._path_for("https://image.tmdb.org/t/p/w500/a.jpg")
    kept.write_bytes(PAGE)
    member.receives(JPEG, "image/jpeg")
    answer = await member.get("/api/img?u=https://image.tmdb.org/t/p/w500/a.jpg")
    assert (answer.status_code, answer.content, kept.read_bytes()) == (200, JPEG, JPEG)


async def test_an_image_that_tmdb_could_not_give_is_asked_for_again(member):
    """Its error page was passed on as an image, which a browser kept for seven days."""
    address = "/api/img?u=https://image.tmdb.org/t/p/w500/a.jpg"
    member.receives(PAGE, "text/html", status=503)
    refused = await member.get(address)
    assert (refused.status_code, refused.headers.get("cache-control")) == (404, None)
    member.receives(JPEG, "image/jpeg")
    assert (await member.get(address)).status_code == 200


@pytest.mark.parametrize(("announced", "status", "told"), [
    ("video/webm", 200, "video/webm"), ("video/x-matroska; codecs=a", 200, "video/x-matroska"),
    (None, 200, "video/mp4"), ("application/octet-stream", 200, "video/mp4"), ("binary/octet-stream", 200, "video/mp4"),
    ("text/html", 404, None), ("image/svg+xml", 404, None), ("video/mp4, text/html", 404, None), ("video/", 404, None),
])
async def test_a_trailer_is_passed_on_as_a_video_only(member, announced, status, told):
    member.receives(PAGE, announced)
    with patch("api.portal.trailers.stream_emby_trailer", AsyncMock(return_value={"url": "http://emby.test/Videos/t1/stream"})):
        answer = await member.get("/api/portal/trailers/emby/t1")
    assert answer.status_code == status
    if told:
        assert (answer.headers["content-type"], answer.headers["x-content-type-options"]) == (told, "nosniff")
    else:
        assert PAGE not in answer.content
