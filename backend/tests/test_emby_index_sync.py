"""Behavioural contract for the Emby to TMDB index sync helpers."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select

from core.datetimes import to_utc
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.emby_index import _sync, sync_emby_tmdb_index
from tests._emby_index_helpers import upsert as _upsert_index


@pytest.mark.asyncio
async def test_upsert_index_skips_write_when_nothing_changed(db_session):
    """An unchanged item must not bump ``updated_at`` — proof that the sync no
    longer rewrites every row on each pass, so it can run every few minutes
    cheaply. A real field change must still bump it via the column onupdate."""
    await _upsert_index(db_session, "emby-1", 100, "movie", "Title")
    await db_session.commit()
    row = (await db_session.execute(
        select(EmbyTmdbIndex).where(EmbyTmdbIndex.emby_item_id == "emby-1")
    )).scalar_one()
    first_updated = row.updated_at

    # Same data again -> flush no-op, updated_at untouched.
    await _upsert_index(db_session, "emby-1", 100, "movie", "Title")
    await db_session.commit()
    await db_session.refresh(row)
    assert row.updated_at == first_updated

    # A real change -> UPDATE emitted -> onupdate bumps updated_at.
    await _upsert_index(db_session, "emby-1", 100, "movie", "Renamed")
    await db_session.commit()
    await db_session.refresh(row)
    assert row.title == "Renamed"
    assert row.updated_at != first_updated


ADDED, LATER = datetime(2024, 1, 1, tzinfo=UTC), datetime(2025, 1, 1, tzinfo=UTC)


async def _known_of(db, *said) -> tuple:
    """What the index holds of one item, once the media server ``said`` this of it."""
    await _upsert_index(db, "emby-1", *said)
    await db.commit()
    row = (await db.execute(select(EmbyTmdbIndex).execution_options(populate_existing=True))).scalar_one()
    added, enriched = to_utc(row.date_created), to_utc(row.enriched_at)
    return row.production_year, added, row.original_language, row.collection_id, enriched


@pytest.mark.asyncio
@pytest.mark.parametrize("identified_as", [(200, "movie"), (100, "tv")])
@pytest.mark.parametrize("said", [(1999, LATER), (None, None)])
async def test_another_title_under_an_id_starts_from_nothing(db_session, identified_as, said):
    """Corrected in the media server, or an id counted from one again. TMDB numbers each kind apart."""
    db_session.add(EmbyTmdbIndex(
        emby_item_id="emby-1", tmdb_id=100, media_type="movie", title="Title", production_year=1932,
        original_language="en", collection_id=77, enriched_at=ADDED, date_created=ADDED,
    ))
    await db_session.commit()
    assert await _known_of(db_session, *identified_as, "Another title", *said) == (*said, None, None, None)


@pytest.mark.asyncio
async def test_the_year_follows_the_media_server_and_the_date_stays_the_first(db_session):
    """Every copy of the file would change the date, and nobody types the year here."""
    title = (100, "movie", "Title")
    assert await _known_of(db_session, *title, None, None) == (None, None, None, None, None)
    assert await _known_of(db_session, *title, 1932, ADDED) == (1932, ADDED, None, None, None)
    assert await _known_of(db_session, *title, 1933, LATER) == (1933, ADDED, None, None, None)
    assert await _known_of(db_session, *title, None, None) == (1933, ADDED, None, None, None)


class _FakeResp:
    status_code = 200

    def __init__(self, items):
        self._items = items

    def json(self):
        return {"Items": self._items, "TotalRecordCount": len(self._items)}


@pytest.mark.asyncio
async def test_recent_mode_indexes_new_items_without_purging(db_session, monkeypatch):
    """Recent mode upserts the newest items but must NOT purge index rows
    whose Emby item is outside the small window (it has no full view)."""
    # Pre-existing row whose item is not in the recent window.
    await _upsert_index(db_session, "old-emby", 999, "movie", "Old Movie")
    await db_session.commit()

    async def fake_source(_db):
        return {"source": "emby", "url": "http://emby.test", "api_key": "k"}

    async def fake_tmdb_key(_db):
        return None  # items carry ProviderIds, so the TMDB cascade is unused

    class FakeClient:
        async def get(self, url, params=None, headers=None):
            # Recent mode must request the DateCreated sort and the small limit.
            assert params["SortBy"] == "DateCreated"
            assert params["Limit"] == "50"
            if params["IncludeItemTypes"] == "Movie":
                return _FakeResp([{
                    "Id": "new-emby", "Name": "New Movie",
                    "ProductionYear": 2024, "ProviderIds": {"Tmdb": "555"},
                }])
            return _FakeResp([])

    monkeypatch.setattr(_sync, "get_active_media_source", fake_source)
    monkeypatch.setattr(_sync, "_get_tmdb_key", fake_tmdb_key)
    monkeypatch.setattr(_sync, "get_internal_client", lambda: FakeClient())

    result = await sync_emby_tmdb_index(db_session, recent_limit=50)

    assert result["synced"] == 1
    assert result["purged"] == 0
    new_row = (await db_session.execute(
        select(EmbyTmdbIndex).where(EmbyTmdbIndex.emby_item_id == "new-emby")
    )).scalar_one()
    assert new_row.tmdb_id == 555
    # The out-of-window row survived (no purge in recent mode).
    survived = (await db_session.execute(
        select(EmbyTmdbIndex).where(EmbyTmdbIndex.emby_item_id == "old-emby")
    )).scalar_one_or_none()
    assert survived is not None


def _film(number: int) -> dict:
    return {"Id": f"film-{number}", "Name": f"Test Movie {number}", "ProviderIds": {"Tmdb": str(number)}}


@pytest.fixture
def library(monkeypatch):
    """A media server that gives two items a page, whatever it is asked, and what it does between two pages."""
    server = SimpleNamespace(films=[_film(number) for number in range(1, 6)], turn=lambda start: None, says_total=True)

    async def get(_url, params, headers):
        start = int(params.get("StartIndex", 0))
        if params["IncludeItemTypes"] == "Series":
            return _FakeResp([])
        if refused := server.turn(start):
            return refused
        answer = {"Items": server.films[start:start + 2]}
        if server.says_total:
            answer["TotalRecordCount"] = len(server.films)
        return SimpleNamespace(status_code=200, json=lambda: answer)

    monkeypatch.setattr(_sync, "get_internal_client", lambda: SimpleNamespace(get=get))
    monkeypatch.setattr(_sync, "_get_tmdb_key", AsyncMock(return_value=None))
    monkeypatch.setattr(_sync, "get_active_media_source", AsyncMock(
        return_value={"source": "emby", "url": "http://emby.test", "api_key": "k"},
    ))
    return server


async def _indexed(db) -> set[str]:
    return set((await db.execute(select(EmbyTmdbIndex.emby_item_id))).scalars())


@pytest.mark.asyncio
@pytest.mark.parametrize("says_total", [True, False])
async def test_a_library_of_several_pages_is_indexed_whole(db_session, library, says_total):
    """And a title that left it is told gone, however large it is."""
    library.says_total = says_total
    await _upsert_index(db_session, "gone", 999, "movie", "Old Movie")
    await db_session.commit()

    result = await sync_emby_tmdb_index(db_session)

    assert (result["synced"], result["purged"]) == (5, 1)
    assert await _indexed(db_session) == {f"film-{number}" for number in range(1, 6)}


def _no_answer():
    raise httpx.ReadTimeout("too slow")


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", [_no_answer, lambda: SimpleNamespace(status_code=503), lambda: SimpleNamespace(
    status_code=200, json=lambda: _no_json(),
)])
async def test_a_page_that_does_not_come_tells_no_title_gone(db_session, library, problem):
    library.turn = lambda start: problem() if start else None
    await _upsert_index(db_session, "film-5", 5, "movie", "Test Movie 5")
    await db_session.commit()

    result = await sync_emby_tmdb_index(db_session)

    assert (result["synced"], result["purged"]) == (2, 0)
    assert await _indexed(db_session) == {"film-1", "film-2", "film-5"}


def _no_json():
    raise ValueError("the error page of a proxy")


@pytest.mark.asyncio
async def test_a_title_removed_between_two_pages_tells_no_other_gone(db_session, library):
    """The pages that follow move up by one: a title there is on none of them."""
    def turn(start):
        if start == 2:
            del library.films[0]

    library.turn = turn
    await _upsert_index(db_session, "film-3", 3, "movie", "Test Movie 3")
    await db_session.commit()

    result = await sync_emby_tmdb_index(db_session)

    assert result["purged"] == 0
    assert "film-3" in await _indexed(db_session)


def _no_item():
    return SimpleNamespace(status_code=200, json=lambda: {"Items": []})


@pytest.mark.asyncio
@pytest.mark.parametrize("says_total", [True, False])
@pytest.mark.parametrize("trouble", ["replaced", "empty page"])
async def test_a_reading_that_was_disturbed_tells_no_title_gone(db_session, library, trouble, says_total):
    """One title left and another came: there are as many as announced, and yet one is missing."""
    library.says_total = says_total

    def turn(start):
        library.turn = lambda start: None if start == 0 else after(start)

    def after(_start):
        library.turn = lambda start: None
        if trouble == "empty page":
            return _no_item()
        library.films = [*library.films[1:], _film(6)]

    library.turn = turn
    for number in range(1, 6):
        await _upsert_index(db_session, f"film-{number}", number, "movie", f"Test Movie {number}")
    await db_session.commit()

    result = await sync_emby_tmdb_index(db_session)

    assert result["purged"] == 0
    assert {f"film-{number}" for number in range(1, 6)} <= await _indexed(db_session)


@pytest.mark.asyncio
async def test_a_total_that_only_counts_the_page_hides_no_title(db_session, library, monkeypatch):
    whole = _sync.get_internal_client().get

    async def get(url, params, headers):
        answer = (await whole(url, params, headers)).json()
        return SimpleNamespace(status_code=200, json=lambda: {**answer, "TotalRecordCount": len(answer["Items"])})

    monkeypatch.setattr(_sync, "get_internal_client", lambda: SimpleNamespace(get=get))
    await _upsert_index(db_session, "gone", 999, "movie", "Old Movie")
    await db_session.commit()

    result = await sync_emby_tmdb_index(db_session)

    assert result["purged"] == 1
    assert await _indexed(db_session) == {f"film-{number}" for number in range(1, 6)}


def test_emby_scan_tasks_registered_with_expected_defaults():
    from services.scheduler._tasks import TASK_DEFINITIONS
    recent = TASK_DEFINITIONS["emby_recent_scan"]
    full = TASK_DEFINITIONS["emby_full_scan"]
    assert recent["default_sec"] == 300 and recent["default_on"] is True
    assert full["default_sec"] == 7200 and full["default_on"] is True


@pytest.mark.asyncio
async def test_scheduler_handlers_dispatch_correct_mode(db_session, monkeypatch):
    """The recent handler runs the windowed scan, the full handler the complete
    one — proof the scheduler tasks wire to the right sync mode."""
    from services.scheduler import _handlers
    calls = []

    async def fake_sync(_db, *, recent_limit=None):
        calls.append(recent_limit)
        return {"synced": 0}

    monkeypatch.setattr("services.portal.emby_index.sync_emby_tmdb_index", fake_sync)
    await _handlers._handler_emby_recent_scan(db_session)
    await _handlers._handler_emby_full_scan(db_session)
    assert calls == [50, None]
