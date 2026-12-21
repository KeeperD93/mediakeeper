"""Which library a play is filed under: the chain the collector walks, in order.

Emby's own LibraryName wins outright; failing that the CollectionFolder above the item
is resolved, by alias if the folder was renamed on disk; the innermost folder is only a
last resort, and such a fallback is never cached, since it depends on whose view asked.

The two Emby calls this chain makes live next door, in
``test_stats_library_emby_queries``; the routine that replays the chain over stored rows
lives in ``test_stats_library_repair``.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from services.stats_collector._cache import _item_lib_cache
from services.stats_collector._resolver import (
    _match_library_name,
    _resolve_library,
    _session_library,
)
from services.stats_collector.collect import collect_active_sessions
from tests._stats_library_helpers import GET_CLIENT, RESOLVER, _fake_client


@pytest.fixture(autouse=True)
def _clear_lib_cache():
    """The resolver's in-memory cache is module-global — isolate every test."""
    _item_lib_cache.clear()
    yield
    _item_lib_cache.clear()


@pytest.mark.asyncio
async def test_session_library_prefers_embys_own_library_name():
    """Emby's LibraryName wins outright — the Ancestors API is not even called."""
    resolver = AsyncMock(return_value=("Resolved Library", "9"))
    with patch(RESOLVER, resolver):
        out = await _session_library(
            {"LibraryName": "Movies", "ParentName": "Sub-folder"}, "i1", "http://emby", "k",
            {"by_id": {"1": "Movies"}, "by_name": {}},
        )
    assert out == ("Movies", "1")  # the id comes from the known libraries, not a call
    resolver.assert_not_awaited()


@pytest.mark.asyncio
async def test_session_library_resolves_collectionfolder_before_parent():
    """No LibraryName → resolve the CollectionFolder, never the parent folder."""
    with patch(RESOLVER, AsyncMock(return_value=("Real Library", "7"))):
        out = await _session_library(
            {"ParentName": "Sub-folder"}, "i1", "http://emby", "k"
        )
    assert out == ("Real Library", "7")


@pytest.mark.asyncio
async def test_session_library_uses_parent_only_as_last_resort():
    """ParentName is kept only when Emby gives nothing and resolution fails."""
    with patch(RESOLVER, AsyncMock(return_value=(None, None))):
        out = await _session_library(
            {"ParentName": "Sub-folder"}, "i1", "http://emby", "k"
        )
    assert out == ("Sub-folder", None)


@pytest.mark.asyncio
async def test_session_library_none_when_nothing_available():
    with patch(RESOLVER, AsyncMock(return_value=(None, None))):
        out = await _session_library({}, "i1", "http://emby", "k")
    assert out == (None, None)


@pytest.mark.asyncio
async def test_resolve_uses_cache_by_default():
    """A cached item_id short-circuits — no Emby client is even built."""
    _item_lib_cache["i1"] = ("Cached Library", "3")
    client_factory = MagicMock()
    with patch(GET_CLIENT, client_factory):
        out = await _resolve_library("i1", "http://emby", "k")
    assert out == ("Cached Library", "3")
    client_factory.assert_not_called()


@pytest.mark.asyncio
async def test_resolve_logs_diagnostic_on_folder_fallback(caplog):
    """No CollectionFolder + no alias: return the innermost folder and log the
    ancestry — but do NOT cache the fallback (it is view-dependent)."""
    ancestors = [
        {"Type": "Folder", "Name": "Mystery Folder", "Id": "9"},
        {"Type": "Folder", "Name": "root"},
    ]
    aliases = {"by_id": {}, "by_name": {}}
    client = _fake_client(ancestors)
    with patch(GET_CLIENT, return_value=client), \
            caplog.at_level("WARNING", logger="mediakeeper.stats.collector"):
        out = await _resolve_library("i1", "http://emby", "k", aliases)
    assert out == ("Mystery Folder", None)
    assert "i1" not in _item_lib_cache  # fallback slug is not cached
    assert any("no CollectionFolder" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_resolve_does_not_cache_folder_fallback():
    """A raw-folder fallback (resolved=False) is view-dependent and must NOT be
    cached, so a later per-user resolution isn't served the stale slug."""
    slug_client = _fake_client([
        {"Type": "Folder", "Name": "filmsdanimation", "Id": "9"},
        {"Type": "AggregateFolder", "Name": "root"},
    ])
    with patch(GET_CLIENT, return_value=slug_client):
        out1 = await _resolve_library("i1", "http://emby", "k")
    assert out1 == ("filmsdanimation", None)  # returns the fallback
    assert "i1" not in _item_lib_cache        # but does NOT cache it

    real_client = _fake_client([
        {"Type": "CollectionFolder", "Name": "Films d'Animation", "Id": "5"},
    ])
    with patch(GET_CLIENT, return_value=real_client):
        out2 = await _resolve_library("i1", "http://emby", "k", user_id="u1")
    assert out2 == ("Films d'Animation", "5")  # re-queried, not served the stale slug
    assert _item_lib_cache["i1"] == ("Films d'Animation", "5")  # a real library IS cached


def test_match_prefers_collectionfolder():
    ancestors = [
        {"Type": "Folder", "Name": "Sub", "Id": "9"},
        {"Type": "CollectionFolder", "Name": "Movies", "Id": "1"},
    ]
    assert _match_library_name(ancestors) == ("Movies", "1", True)


def test_match_folder_by_id_is_resolved():
    ancestors = [{"Type": "Folder", "Name": "Renamed On Disk", "Id": "42"}]
    aliases = {"by_id": {"42": "Movies"}, "by_name": {}}
    assert _match_library_name(ancestors, aliases) == ("Movies", "42", True)


def test_match_folder_by_name_is_resolved():
    ancestors = [{"Type": "Folder", "Name": "Films", "Id": "8"}]
    aliases = {"by_id": {"8": "Films"}, "by_name": {"films": "Films"}}
    assert _match_library_name(ancestors, aliases) == ("Films", "8", True)


def test_match_raw_fallback_is_not_resolved():
    ancestors = [
        {"Type": "Folder", "Name": "Mystery", "Id": "9"},
        {"Type": "Folder", "Name": "root"},
    ]
    assert _match_library_name(ancestors, {"by_id": {}, "by_name": {}}) == ("Mystery", None, False)


def test_match_nothing_usable():
    assert _match_library_name([{"Type": "Folder", "Name": "root"}]) == (None, None, False)


@pytest.mark.asyncio
async def test_collect_skips_intro_and_trailer_types(db_session):
    """Non-catalogued playback (Cinema Mode intros = Type 'Video', pre-roll
    trailers = Type 'Trailer') is never tracked; catalogued content is, and the
    session's Emby user id is forwarded to the resolver."""
    sessions = [
        {"UserId": "U1", "UserName": "Alice", "Id": "S1", "PlayState": {},
         "NowPlayingItem": {"Id": "INTRO-1", "Name": "Cinema_intro", "Type": "Video"}},
        {"UserId": "U1", "UserName": "Alice", "Id": "S2", "PlayState": {},
         "NowPlayingItem": {"Id": "TRAILER-1", "Name": "Pre-roll", "Type": "Trailer"}},
        {"UserId": "U9", "UserName": "Bob", "Id": "S3", "PlayState": {},
         "NowPlayingItem": {"Id": "MOVIE-1", "Name": "Sample Movie", "Type": "Movie"}},
        {"UserId": "U9", "UserName": "Bob", "Id": "S4", "PlayState": {},
         "NowPlayingItem": {"Id": "EP-1", "Name": "S01E01", "Type": "Episode"}},
    ]
    seen = []

    def _lib(np, item_id, url, api_key, aliases=None, user_id=None):
        seen.append((item_id, user_id))
        return "Films", "lib-films"

    with patch(
        "services.stats_collector.collect.get_active_media_source",
        new=AsyncMock(return_value={"source": "emby", "url": "http://e", "api_key": "k"}),
    ), patch(
        "services.stats_collector.collect.get_raw_sessions",
        new=AsyncMock(return_value=sessions),
    ), patch(
        "services.stats_collector.collect.fetch_stored_positions",
        new=AsyncMock(return_value={}),
    ), patch(
        "services.stats_collector.collect._session_library",
        new=AsyncMock(side_effect=_lib),
    ), patch(
        "services.stats_collector.collect.session_file_name", new=AsyncMock(return_value=None),
    ), patch(
        "services.stats_collector.collect._after_rows_closed", new=AsyncMock(),
    ):
        await collect_active_sessions(db_session)

    tracked = {r.item_id for r in (await db_session.execute(select(PlaybackSession))).scalars().all()}
    assert tracked == {"MOVIE-1", "EP-1"}                   # only catalogued content
    assert ("MOVIE-1", "U9") in seen                        # session user id forwarded
    assert all(iid not in ("INTRO-1", "TRAILER-1") for iid, _ in seen)  # skipped pre-resolution
