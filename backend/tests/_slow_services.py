"""The application behind a real pool, asking Emby, TMDB and the others: none answers before every
connection to the database is given back, or a while when one is not. Fictional data only."""
import asyncio
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import AsyncAdaptedQueuePool

import main
from api import core_routes
from constants.watchlist import SCAN_RESULTS_KEY, TRACKED_KEY
from core import app_startup, database, http_client
from models.playback_stats import LibraryCache, PlaybackCompletion, PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.follow import SeriesFollow
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.settings import Setting
from models.user import User
from models.watchlist_scans import WatchlistScan
from services.logs import _config as log_config
from services.logs import _files as log_files
from services.portal import adult_marks_cache, discover_lists, image_cache
from tests._cold_start import cold_start
from tests._empty_schema import empty_schema
from tests._postgres_database import POSTGRES
from tests._session_tokens import session_token
from tests._writes_elsewhere import nothing_written_outside

# So that some wait for their turn, and not only for the services.
_AT_ONCE = 3
# A page gives its connection back at once, or never: how long before saying which, while nothing moves.
_PATIENCE_S = 1.0
# What a turn of the loop counts for at most: one that a page kept busy says nothing of the connections.
_TURN_S = 0.02
_CSRF = "pytest-csrf-token-padded-to-pass-allowlist"

_NOW = datetime.now(UTC)
_HOUR_TICKS = 36 * 10**9
_SETTINGS = {
    "emby.enabled": "true", "emby.url": "http://emby.test", "emby.api_key": "k",
    "tmdb.enabled": "true", "tmdb.api_key": "k",
    "opensubtitles.enabled": "true", "opensubtitles.api_key": "k",
}
_UPCOMING = {"episode": 1, "name": "Story", "status": "upcoming", "air_date": (_NOW + timedelta(days=1)).date().isoformat()}
_SCANNED = [
    {"tmdb_id": tmdb_id, "name": "Test Show", "seasons": [{"season": 1, "name": "Season 1", "episodes": [_UPCOMING]}]}
    for tmdb_id in (12, 14)
]

# Two of each, so that a page asking for several things at once does.
_FILMS = [{
    "Id": item_id, "Name": f"Test Movie {tmdb_id}", "Type": "Movie", "ProviderIds": {"Tmdb": str(tmdb_id)},
    "ImageTags": {"Primary": "x"}, "RunTimeTicks": _HOUR_TICKS, "DateCreated": _NOW.isoformat(), "Genres": ["Drama"],
    "UserData": {"PlaybackPositionTicks": 10**9, "PlayCount": 2, "Played": True},
} for item_id, tmdb_id in (("i1", 11), ("i2", 13))]
_EPISODES = [{
    "Id": item_id, "Name": "Story", "Type": "Episode", "SeriesId": series_id, "SeriesName": f"Test Show {series_id}",
    "ParentIndexNumber": 1, "IndexNumber": 1, "RunTimeTicks": _HOUR_TICKS, "ProviderIds": {}, "ImageTags": {"Primary": "x"},
    "UserData": {"PlaybackPositionTicks": 10**9, "PlayCount": 2, "Played": played},
} for item_id, series_id, played in (("e1", "s1", True), ("e2", "s2", False))]
_SERIES = [{
    "Id": item_id, "Name": f"Test Show {item_id}", "Type": "Series", "ProviderIds": {"Tmdb": str(tmdb_id)},
    "ImageTags": {"Primary": "x"}, "DateCreated": _NOW.isoformat(),
} for item_id, tmdb_id in (("s1", 12), ("s2", 14))]
_ACTIVITY = [
    {"Id": 1, "Type": "playback.start", "Date": _NOW.isoformat(), "Name": "Play", "UserId": "u9", "ItemId": "i1"},
    {"Id": 2, "Type": "user.created", "Date": _NOW.isoformat(), "Name": "Account", "UserId": "u8"},
]
_FROM_EMBY = {
    "/Library/VirtualFolders": [{"ItemId": "l1", "Name": "Shows", "CollectionType": "tvshows"}],
    "/Users": [{"Id": "u1", "Name": "alice", "Policy": {}}, {"Id": "u2", "Name": "bob", "Policy": {}}],
    "/Sessions": [{
        "Id": "p1", "UserId": "u1", "UserName": "alice", "NowPlayingItem": _FILMS[0], "PlayState": {"PositionTicks": 1},
    }],
    "/System/ActivityLog/Entries": {"Items": _ACTIVITY},
    "/Items/i1/LocalTrailers": [],
    "/Items/i2/LocalTrailers": [],
}
_ITEMS = {"Id": "server", "Items": [*_FILMS, *_SERIES, *_EPISODES], "TotalRecordCount": 6}
_TITLE = {
    "id": 11, "title": "Test Movie", "name": "Test Show", "overview": "", "genres": [{"id": 18, "name": "Drama"}],
    "original_language": "ja", "runtime": 90, "episode_run_time": [45], "vote_average": 7.1, "genre_ids": [18],
    "poster_path": "/a.jpg", "backdrop_path": "/b.jpg", "release_date": "2026-01-01", "first_air_date": "2026-01-01",
    "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 1}],
    "episodes": [{"episode_number": 1, "name": "Episode 1", "air_date": _UPCOMING["air_date"]}],
    "videos": {"results": [{"site": "YouTube", "type": "Trailer", "iso_639_1": "en", "key": "abc", "name": "Trailer"}]},
}
_FROM_TMDB = {
    **_TITLE, "results": [{**_TITLE, "media_type": "movie"}, {**_TITLE, "id": 12, "media_type": "tv"}], "total_pages": 1,
}


class SlowServices:
    """Takes the place of the clients of ``core.http_client``, and says which pages asked them, and
    which held a connection meanwhile."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine, self._pool = engine.sync_engine, engine.pool
        self._at_work: set[int] = set()  # the connections whose query or commit is not over
        self._moves = 0
        self._page = ""
        self.asked: set[str] = set()
        self.held: set[str] = set()
        self.status: int | None = 200  # ``None``: they never answer.

    @contextmanager
    def watching_the_database(self) -> Iterator[None]:
        """The writes of the other visitors take their time on a busy machine."""
        def begins(connection, *_) -> None:
            self._moves += 1
            self._at_work.add(id(connection.connection.dbapi_connection))

        def is_over(connection, *_) -> None:
            self._moves += 1
            self._at_work.discard(id(connection.connection.dbapi_connection))

        def comes_back(connection, _record) -> None:
            self._moves += 1
            self._at_work.discard(id(connection))

        moments = {
            "before_cursor_execute": begins, "after_cursor_execute": is_over,
            # Nothing tells the end of these two: the session gives its connection back.
            "commit": begins, "rollback": begins, "checkin": comes_back,
        }
        for moment, note in moments.items():
            event.listen(self._engine, moment, note)
        try:
            yield
        finally:
            for moment, note in moments.items():
                event.remove(self._engine, moment, note)

    async def _keeps_one(self) -> bool:
        """Whether a connection stays out while the database has nothing left to do."""
        idle_s = 0.0
        while self._pool.checkedout() and idle_s < _PATIENCE_S:
            moves, began = self._moves, time.monotonic()
            await asyncio.sleep(0.002)
            still = moves == self._moves and not self._at_work
            idle_s = idle_s + min(time.monotonic() - began, _TURN_S) if still else 0.0
        return bool(self._pool.checkedout())

    async def open_at_once(
        self, visitor: httpx.AsyncClient, page: str, *, visitors: int = _AT_ONCE, **options,
    ) -> httpx.Response:
        """The answer several visitors got: all the same one."""
        self._page = page
        async with asyncio.timeout(30):
            answers = await asyncio.gather(
                *(visitor.request("POST" if options else "GET", page, **options) for _ in range(visitors))
            )
        assert len({answer.status_code for answer in answers}) == 1, [answer.text for answer in answers]
        return answers[0]

    async def get(self, url: str, **_options) -> httpx.Response:
        page = self._page
        self.asked.add(page)
        await asyncio.sleep(0.003)  # Whoever opens the page at the same time takes theirs meanwhile.
        if page not in self.held and await self._keeps_one():
            self.held.add(page)
        request = httpx.Request("GET", str(url))
        if self.status is None:
            raise httpx.ReadTimeout("no answer", request=request)
        if self.status == 200 and "/Images/" in request.url.path:
            return httpx.Response(200, content=b"\xff\xd8\xff test", headers={"content-type": "image/jpeg"}, request=request)
        body = _FROM_EMBY.get(request.url.path, _ITEMS) if request.url.host == "emby.test" else _FROM_TMDB
        return httpx.Response(self.status, json=body if self.status == 200 else {}, request=request)

    async def post(self, url: str, **options) -> httpx.Response:
        return await self.get(url, **options)


@pytest.fixture
async def site(workspace_tmp_path):
    """A pool that checks a connection before giving it, as in production. On PostgreSQL, that one."""
    if POSTGRES:
        yield database.engine
        return
    path = workspace_tmp_path / "site.sqlite"
    path.write_bytes(empty_schema())
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path.as_posix()}", poolclass=AsyncAdaptedQueuePool, max_overflow=45, pool_pre_ping=True,
    )
    yield engine
    await engine.dispose()


@pytest.fixture
async def services(monkeypatch, workspace_tmp_path, site):
    async with async_sessionmaker(site, expire_on_commit=False)() as db:
        await _fill(db)
    services = SlowServices(site)
    # The sessions of the requests, and those the code opens for itself.
    monkeypatch.setitem(database.AsyncSessionLocal.kw, "bind", site)
    monkeypatch.setitem(main.app.dependency_overrides, database.get_db, database.get_db)
    for module in (adult_marks_cache, discover_lists):  # sent elsewhere by ``conftest.py``
        monkeypatch.setattr(module, "AsyncSessionLocal", database.AsyncSessionLocal)
    monkeypatch.setattr(core_routes, "engine", site)
    monkeypatch.setattr(app_startup, "_db_ready", True)
    for client in ("_internal_client", "_media_stream_client", "_external_client"):
        monkeypatch.setattr(http_client, client, services)
    monkeypatch.setattr(image_cache, "CACHE_DIR", workspace_tmp_path / "images")
    for module in (log_config, log_files):
        monkeypatch.setattr(module, "LOG_DIR", workspace_tmp_path / "logs")
    monkeypatch.setenv("MK_ADMIN_USERS", "alice")
    with nothing_written_outside(workspace_tmp_path) as elsewhere, services.watching_the_database():
        yield services
    assert elsewhere == []


@pytest.fixture
def forget(services):
    """Each page is opened as the first one after a start."""
    forget = cold_start()
    yield forget
    forget()


@pytest.fixture
async def alice(services):
    cookies = {
        "rq_token": session_token("alice", "portal"), "mk_token": session_token("alice", "admin"), "mk_csrf": _CSRF,
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app), base_url="http://test", cookies=cookies,
        headers={"X-MK-Locale": "en", "X-CSRF-Token": _CSRF},  # Not the language of the library: titles are asked for.
    ) as visitor:
        yield visitor


async def _fill(db: AsyncSession) -> None:
    """Alice, an administrator who watches, asks for, follows and tracks what the services know."""
    alice = User(username="alice", hashed_password="unused", is_active=True, must_change_password=False)
    db.add(alice)
    await db.flush()
    scan = {"series": _SCANNED, "total_missing": 0, "total_upcoming": 2}
    films = [{"tmdb_id": tmdb_id, "media_type": "movie", "name": "Test Movie", "release_date": "2026-01-01"} for tmdb_id in (11, 13)]
    db.add_all([
        UserProfile(
            user_id=alice.id, display_name="Alice", role="admin", account_active=True, source="emby",
            display_name_must_set=False,
            emby_user_id="u1", favorite_genres=["18"],
        ),
        *(Setting(key=key, value=value) for key, value in _SETTINGS.items()),
        LibraryCache(lib_id="l1", name="Shows", collection_type="tvshows", updated_at=_NOW),
        *(EmbyTmdbIndex(emby_item_id=item["Id"], tmdb_id=int(item["ProviderIds"]["Tmdb"]), media_type="movie", title=item["Name"])
          for item in _FILMS),
        *(EmbyTmdbIndex(emby_item_id=item["Id"], tmdb_id=int(item["ProviderIds"]["Tmdb"]), media_type="tv", title=item["Name"])
          for item in _SERIES),
        *(MediaRequest(user_id=alice.id, tmdb_id=tmdb_id, media_type="movie", title="Test Movie") for tmdb_id in (11, 13)),
        *(SeriesFollow(user_id=alice.id, tmdb_id=tmdb_id, title="Test Show") for tmdb_id in (12, 14)),
        WatchlistScan(scan_key=SCAN_RESULTS_KEY, data=json.dumps(scan)),
        WatchlistScan(scan_key=TRACKED_KEY, data=json.dumps(films)),
    ])
    for days, item in enumerate([*_FILMS, *_EPISODES, _FILMS[0]], start=1):
        await _add_play(db, _NOW - timedelta(days=days), item)
    await db.commit()


async def _add_play(db: AsyncSession, at: datetime, item: dict) -> None:
    who_and_what = {
        "user_id": "u1", "user_name": "alice", "item_id": item["Id"], "item_type": item["Type"], "item_name": item["Name"],
        "series_name": item.get("SeriesName"), "season_number": item.get("ParentIndexNumber"),
        "episode_number": item.get("IndexNumber"), "watched_seconds": 3600,
    }
    play = PlaybackSession(
        session_key=str(at), started_at=at, last_seen_at=at, is_active=False, exclusive_seconds=3600, measured=True,
        duration_ticks=_HOUR_TICKS, position_ticks=_HOUR_TICKS, library_name="Shows", library_id="l1", **who_and_what,
    )
    db.add(play)
    await db.flush()
    db.add(PlaybackCompletion(session_id=play.id, completed_at=at, runtime_seconds=3600, **who_and_what))
