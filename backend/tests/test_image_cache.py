"""On-disk image proxy cache + Settings → Scheduler integration.

Pins:
- ``_normalize`` rewrites poster_url to the proxy when the flag is ON
  and leaves the raw TMDB URL alone otherwise.
- ``fetch_or_serve`` writes the bytes to disk on a cache miss and
  reads them back on the next call without hitting the network.
- ``clear_cache`` empties the directory + zeros the counters.
- The folder stays under ``MAX_CACHE_BYTES`` at the cost of one reading of it at a time,
  and holds whole images only.
- The stats payload matches the shape consumed by the admin readout.
"""
from __future__ import annotations

import errno
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from services.portal import image_cache
from tests.conftest import BACKEND_ROOT


@pytest.fixture(autouse=True)
def _isolated_cache_dir(tmp_path, monkeypatch):
    """Redirect every test to a throwaway directory + reset state."""
    monkeypatch.setattr(image_cache, "CACHE_DIR", tmp_path)
    image_cache._stats["hits"] = 0
    image_cache._stats["misses"] = 0
    # Reset the enable snapshot so each test starts from a known state.
    image_cache._enabled = False
    image_cache._enabled_last_refresh = 0.0
    monkeypatch.setattr(image_cache, "_measured", (float("-inf"), 0))
    yield


@pytest.mark.asyncio
async def test_proxied_url_rewrites_tmdb_only():
    """TMDB CDN URLs go through the proxy; anything else stays untouched."""
    tmdb = "https://image.tmdb.org/t/p/w300/abc.jpg"
    assert image_cache.proxied_url(tmdb).startswith("/api/img?u=")
    assert image_cache.proxied_url("https://example.com/x.jpg") == (
        "https://example.com/x.jpg"
    )
    assert image_cache.proxied_url("") == ""


def test_normalize_uses_proxy_when_flag_on():
    """The discover lists ``_normalize`` helper inherits the rewrite."""
    from services.portal.discover_lists import _normalize

    tmdb_raw = {
        "id": 1,
        "media_type": "movie",
        "title": "Test",
        "poster_path": "/abc.jpg",
        "backdrop_path": "/bg.jpg",
    }

    image_cache._enabled = False
    out_off = _normalize(tmdb_raw)
    assert out_off["poster_url"].startswith("https://image.tmdb.org/")
    assert out_off["backdrop"].startswith("https://image.tmdb.org/")

    image_cache._enabled = True
    out_on = _normalize(tmdb_raw)
    assert out_on["poster_url"].startswith("/api/img?u=")
    assert out_on["backdrop"].startswith("/api/img?u=")


@pytest.mark.asyncio
async def test_fetch_writes_to_disk_then_serves_from_cache(monkeypatch):
    """First call downloads + writes; second call reads disk only."""
    monkeypatch.setattr(image_cache, "_enabled", True)
    tmdb_url = "https://image.tmdb.org/t/p/w300/abc.jpg"
    fake_bytes = b"\xff\xd8\xff test"

    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.content = fake_bytes
    fake_resp.headers = {"content-type": "image/jpeg"}

    fake_client = MagicMock()
    fake_client.get = AsyncMock(return_value=fake_resp)

    with patch(
        "services.portal.image_cache.get_external_client",
        return_value=fake_client,
    ):
        content_first, ct_first = await image_cache.fetch_or_serve(tmdb_url)

    assert content_first == fake_bytes
    assert ct_first == "image/jpeg"
    assert image_cache._stats["misses"] == 1
    assert image_cache._stats["hits"] == 0
    # File must be on disk now.
    cached_path = image_cache._path_for(tmdb_url)
    assert cached_path.exists()
    assert cached_path.read_bytes() == fake_bytes

    # Second call hits the disk without calling the upstream client.
    fake_client.get.reset_mock()
    with patch(
        "services.portal.image_cache.get_external_client",
        return_value=fake_client,
    ):
        content_second, _ = await image_cache.fetch_or_serve(tmdb_url)

    assert content_second == fake_bytes
    fake_client.get.assert_not_called()
    assert image_cache._stats["hits"] == 1
    assert image_cache._stats["misses"] == 1


@pytest.mark.asyncio
async def test_clear_cache_empties_dir_and_resets_counters(monkeypatch):
    """After clear, no files, zero hits/misses."""
    monkeypatch.setattr(image_cache, "_enabled", True)
    tmdb_url = "https://image.tmdb.org/t/p/w300/abc.jpg"
    fake_bytes = b"\xff\xd8\xff test"

    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.content = fake_bytes
    fake_resp.headers = {"content-type": "image/jpeg"}

    fake_client = MagicMock()
    fake_client.get = AsyncMock(return_value=fake_resp)
    with patch(
        "services.portal.image_cache.get_external_client",
        return_value=fake_client,
    ):
        await image_cache.fetch_or_serve(tmdb_url)

    assert image_cache._stats["misses"] == 1
    assert image_cache._path_for(tmdb_url).exists()

    removed = image_cache.clear_cache()
    assert removed == 1
    assert image_cache._stats["hits"] == 0
    assert image_cache._stats["misses"] == 0
    assert not image_cache._path_for(tmdb_url).exists()


def test_stats_payload_shape():
    """Required keys for the admin readout."""
    stats = image_cache.get_cache_stats()
    for k in ("name", "hits", "misses", "keys", "max_keys", "ttl_seconds", "value_bytes"):
        assert k in stats
    # Neither a number of images nor a TTL: the cap is on their size.
    assert stats["max_keys"] is None
    assert stats["ttl_seconds"] is None


@pytest.mark.asyncio
async def test_refresh_flag_caches_for_ttl(db_session, monkeypatch):
    """Reading the toggle twice within the TTL hits the DB once."""
    from services.settings import _kv

    call_count = {"n": 0}
    original_get_setting = _kv.get_setting

    async def counting_get_setting(*args, **kwargs):
        call_count["n"] += 1
        return await original_get_setting(*args, **kwargs)

    monkeypatch.setattr(
        "services.portal.image_cache.get_setting", counting_get_setting
    )

    await image_cache.refresh_enabled_flag(db_session, force=True)
    initial_calls = call_count["n"]
    # Second call within the TTL doesn't query.
    await image_cache.refresh_enabled_flag(db_session)
    assert call_count["n"] == initial_calls
    # Forced refresh always queries.
    await image_cache.refresh_enabled_flag(db_session, force=True)
    assert call_count["n"] == initial_calls + 1


@pytest.mark.asyncio
async def test_proxy_endpoint_rejects_non_tmdb_urls(client):
    """Endpoint guards against SSRF — only TMDB CDN allowed through."""
    resp = await client.get(
        "/api/img?u=https%3A%2F%2Fexample.com%2Fevil.jpg"
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "invalid_image_url"


@pytest.mark.asyncio
async def test_proxy_endpoint_rejects_userinfo_bypass(client):
    """``https://image.tmdb.org@evil.com/x`` parses with hostname ``evil.com``."""
    bypass = "https%3A%2F%2Fimage.tmdb.org%40evil.com%2Fposter.jpg"
    resp = await client.get(f"/api/img?u={bypass}")
    assert resp.status_code == 400
    assert resp.json()["detail"] == "invalid_image_url"


@pytest.mark.asyncio
async def test_proxy_endpoint_rejects_trailing_dot_subdomain(client):
    """``image.tmdb.org.evil.com`` must not pass the strict host check."""
    bypass = "https%3A%2F%2Fimage.tmdb.org.evil.com%2Fposter.jpg"
    resp = await client.get(f"/api/img?u={bypass}")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_proxy_endpoint_rejects_http_scheme(client):
    """``http://`` is below the bar even for the otherwise-allowed host."""
    resp = await client.get(
        "/api/img?u=http%3A%2F%2Fimage.tmdb.org%2Fposter.jpg"
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_fetch_or_serve_raises_on_non_tmdb_url():
    """Defence in depth: the internal helper refuses non-TMDB URLs too."""
    from core.url_safety import UnsafeOutboundURL

    with pytest.raises(UnsafeOutboundURL) as exc:
        await image_cache.fetch_or_serve("https://evil.example.com/x.jpg")
    assert exc.value.reason == "image_url_rejected"


@pytest.mark.parametrize(
    "url,expected_suffix",
    [
        ("https://image.tmdb.org/t/p/w300/abc.jpg", ".jpg"),
        ("https://image.tmdb.org/t/p/w300/abc.JPEG", ".jpeg"),
        ("https://image.tmdb.org/t/p/w300/abc.PNG", ".png"),
        ("https://image.tmdb.org/t/p/w300/abc.webp", ".webp"),
        ("https://image.tmdb.org/t/p/w300/abc.gif", ".gif"),
        # Unknown extensions must fall back to ``.bin`` so the cache
        # filename cannot inherit a user-controlled string.
        ("https://image.tmdb.org/t/p/w300/abc.evil", ".bin"),
        ("https://image.tmdb.org/t/p/w300/abc.txt", ".bin"),
        # No extension also falls back to ``.bin`` (was the historical
        # default; the allowlist preserves the behaviour).
        ("https://image.tmdb.org/t/p/w300/abc", ".bin"),
    ],
)
def test_path_for_allowlists_suffix(url, expected_suffix):
    """Cache filename suffix is restricted to the 5 image types served
    by TMDB; anything else collapses to ``.bin`` so a crafted URL can
    never seed a user-controlled extension into the cache directory."""
    assert image_cache._path_for(url).suffix == expected_suffix


@pytest.mark.asyncio
async def test_fetch_or_serve_dispatches_to_hardcoded_tmdb_host():
    """The outbound URL passed to ``client.get`` must be built from the
    literal ``image.tmdb.org`` host, never the (potentially crafted)
    original URL string. This is the runtime equivalent of the static
    analysis barrier — even if a future caller skipped the upfront
    ``is_allowed_image_url`` guard, the request can only ever target
    the TMDB CDN.
    """
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.content = b"\xff\xd8\xff test"
    fake_resp.headers = {"content-type": "image/jpeg"}

    fake_client = MagicMock()
    fake_client.get = AsyncMock(return_value=fake_resp)

    # Original URL uses a trailing dot — the safe URL must drop it.
    crafted = "https://image.tmdb.org./t/p/w300/abc.jpg?lang=fr"
    with patch(
        "services.portal.image_cache.get_external_client",
        return_value=fake_client,
    ):
        await image_cache.fetch_or_serve(crafted)

    fake_client.get.assert_called_once()
    sent_url = fake_client.get.call_args.args[0]
    # The same image whatever follows the "?".
    assert sent_url == "https://image.tmdb.org/t/p/w300/abc.jpg"


# How much room it takes

IMAGE = "https://image.tmdb.org/t/p/w500/test.jpg"
WHOLE = b"\xff\xd8\xff" + b"x" * 97


@pytest.fixture
def source(monkeypatch):
    """The setting is on, and TMDB gives this image for any address."""
    class Source:
        async def get(self, *_, **__):
            return httpx.Response(200, content=WHOLE, headers={"content-type": "image/jpeg"})

    monkeypatch.setattr(image_cache, "get_external_client", Source)
    monkeypatch.setattr(image_cache, "_enabled", True)


def test_the_folder_is_read_by_one_at_a_time(monkeypatch):
    """The posters of one page all come at once: each would start a reading of its own."""
    readings = []

    def slowly():
        readings.append(1)
        time.sleep(0.2)
        return {"value_bytes": 0}

    monkeypatch.setattr(image_cache, "get_cache_stats", slowly)
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(lambda _: image_cache._is_full(), range(8))) == [False] * 8
    assert len(readings) == 1


async def test_what_is_written_counts_before_the_next_reading(source, monkeypatch, tmp_path):
    monkeypatch.setattr(image_cache, "MAX_CACHE_BYTES", 5 * len(WHOLE))
    for n in range(20):
        assert (await image_cache.fetch_or_serve(f"https://image.tmdb.org/t/p/w500/{n}.jpg"))[0] == WHOLE
    assert len(list(tmp_path.iterdir())) == 5


@pytest.mark.parametrize("after", ["it is emptied", "a minute"])
def test_a_full_cache_keeps_images_again_after(monkeypatch, after):
    """A minute: its files may have been removed by hand."""
    measured_at = time.monotonic() - (61 if after == "a minute" else 0)
    monkeypatch.setattr(image_cache, "_measured", (measured_at, image_cache.MAX_CACHE_BYTES))
    if after == "it is emptied":
        assert image_cache._is_full()
        image_cache.clear_cache()
    assert not image_cache._is_full()


async def test_an_image_is_there_once_whole(source, monkeypatch, tmp_path):
    """Neither while it is written nor after a full disk: a browser would keep half of it seven days."""
    write, seen_meanwhile = Path.write_bytes, []

    def disk_fills_up(path, content):
        write(path, content[:50])
        seen_meanwhile.append(image_cache._path_for(IMAGE).exists())
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", disk_fills_up)
    assert (await image_cache.fetch_or_serve(IMAGE))[0] == WHOLE
    assert (seen_meanwhile, list(tmp_path.iterdir())) == ([False], [])

    monkeypatch.setattr(Path, "write_bytes", write)
    for _ in range(2):
        assert (await image_cache.fetch_or_serve(IMAGE))[0] == WHOLE
    assert [path.read_bytes() for path in tmp_path.iterdir()] == [WHOLE]


@pytest.mark.parametrize(("answer", "said"), [
    (httpx.Response(404), ["upstream HTTP 404 for"]),
    # A clock, a certificate or a firewall: the kind alone would not tell them apart.
    (httpx.ConnectError("certificate verify failed"), ["ConnectError certificate verify failed"] * 2),
])
async def test_the_log_says_why_an_image_is_missing_and_little_of_its_address(client, monkeypatch, caplog, answer, said):
    class Source:
        async def get(self, *_, **__):
            if isinstance(answer, Exception):
                raise answer
            return answer

    monkeypatch.setattr(image_cache, "get_external_client", Source)
    await client.get("/api/img", params={"u": "https://image.tmdb.org/" + "a" * 5_000})

    lines = [record.getMessage() for record in caplog.records if "a" * 50 in record.getMessage()]
    assert [text in line for text, line in zip(said, lines, strict=True)] == [True] * len(said)
    assert max(map(len, lines)) < 600


async def test_a_folder_that_cannot_be_used_costs_no_image(source, monkeypatch, tmp_path):
    taken = tmp_path / "a-file"
    taken.write_text("not a folder")
    monkeypatch.setattr(image_cache, "CACHE_DIR", taken)
    assert (await image_cache.fetch_or_serve(IMAGE))[0] == WHOLE


@pytest.mark.parametrize(("locale", "unit"), [("fr", "Go"), ("en", "GB")])
def test_the_setting_says_how_much_room_it_takes(locale, unit):
    texts = json.loads((BACKEND_ROOT.parent / f"frontend/src/locales/{locale}.json").read_text(encoding="utf-8"))
    said = texts["settings"]["network"]["imageCache"]["desc"]
    assert f"{image_cache.MAX_CACHE_BYTES // 1024 ** 3} {unit}" in said
