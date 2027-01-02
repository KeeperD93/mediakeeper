"""Nobody checks what the media server says of a title: one that no column can hold costs none of the others.

SQLite holds any number and any length: what is refused is tried on PostgreSQL.
"""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event, select

from models.healthcheck import HealthCheckResult
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.healthcheck import scan as health_scan
from services.portal.emby_index import _sync, sync_emby_tmdb_index
from tests._library_inventory_helpers import MediaServer, film, library, read, titles
from tests._postgres_database import needs_postgres

SOURCE = {"source": "emby", "url": "http://media.test", "api_key": "k"}
LONG, HUGE = "A" * 700, 10**12

ODD = {
    "a number past any title": {"ProviderIds": {"Tmdb": str(HUGE)}},
    "a negative number": {"ProviderIds": {"Tmdb": "-5"}},
    "no number at all": {"ProviderIds": {"Tmdb": float("inf")}},
    "a year of six digits": {"ProductionYear": 201_999},
    "a name past its column": {"Name": LONG},
    "half an emoji and a null": {"Name": "Test \ud83d\x00 Movie"},
    "the first day of all, east of Greenwich": {"DateCreated": "0001-01-01T00:00:00.0000000+14:00"},
}
KEPT = {"a year of six digits", "a name past its column", "half an emoji and a null", "the first day of all, east of Greenwich"}


def _movie(number: int, **odd) -> dict:
    return {"Id": f"film-{number}", "Name": f"Test Movie {number}", "ProductionYear": 2019, "ProviderIds": {"Tmdb": str(number)}, **odd}


@pytest.fixture
def scan(monkeypatch, db_session):
    """A scan of these films, by a media server that gives them all at once."""
    async def run(films: list[dict], **how) -> dict:
        async def get(_url, params, headers):
            items = films if params["IncludeItemTypes"] == "Movie" and params["StartIndex"] == "0" else []
            return SimpleNamespace(status_code=200, json=lambda: {"Items": items, "TotalRecordCount": len(films)})

        monkeypatch.setattr(_sync, "get_internal_client", lambda: SimpleNamespace(get=get))
        return await sync_emby_tmdb_index(db_session, **how)

    monkeypatch.setattr(_sync, "_get_tmdb_key", AsyncMock(return_value=None))
    monkeypatch.setattr(_sync, "get_active_media_source", AsyncMock(return_value=SOURCE))
    return run


async def _indexed(db) -> dict[str, EmbyTmdbIndex]:
    db.expire_all()
    return {row.emby_item_id: row for row in await db.scalars(select(EmbyTmdbIndex))}


@pytest.mark.parametrize("how", [{}, {"recent_limit": 50}], ids=["the whole library", "the newest"])
async def test_odd_titles_keep_no_other_out_of_the_index(db_session, scan, how):
    films = [_movie(number) for number in range(1, 20)]
    for number, odd in enumerate(ODD.values()):
        films[2 * number] = _movie(100 + number, **odd)
    await scan(films, **how)

    rows = await _indexed(db_session)
    assert {row for row in rows if int(row[5:]) < 100} == {item["Id"] for item in films if int(item["Id"][5:]) < 100}
    assert {name for number, name in enumerate(ODD) if f"film-{100 + number}" in rows} == KEPT
    by_name = {name: rows.get(f"film-{100 + number}") for number, name in enumerate(ODD)}
    assert by_name["a year of six digits"].production_year is None
    assert by_name["a name past its column"].title == LONG[:500]
    assert by_name["half an emoji and a null"].title == "Test  Movie"


@needs_postgres
async def test_a_title_the_database_refuses_is_left_out_alone_and_told(db_session, scan, caplog):
    films = [_movie(number) for number in range(1, 701)]
    films[333]["Id"] = "x" * 65  # past its column, and nothing else can stand for an id
    asked = []
    event.listen(db_session.bind.sync_engine, "before_cursor_execute", lambda *args: asked.append(args[2]))

    result = await scan(films)
    assert (result["synced"], len(await _indexed(db_session))) == (699, 699)
    [told] = [record.getMessage() for record in caplog.records if "left out" in record.getMessage()]
    assert told.startswith(f"[EMBY_INDEX] 'Test Movie 334' ({'x' * 65}) is left out")
    assert len(asked) < 120  # cut in two nine times, and not one question for each title


async def test_a_scan_asks_as_much_for_many_titles_as_for_few(db_session, scan):
    """What it reads: SQLite writes each row by itself."""
    async def asks(count: int) -> int:
        asked = []
        listen = lambda *args: asked.append(args[2])  # noqa: E731
        event.listen(db_session.bind.sync_engine, "before_cursor_execute", listen)
        await scan([_movie(number) for number in range(1, count + 1)])
        event.remove(db_session.bind.sync_engine, "before_cursor_execute", listen)
        return len([one for one in asked if one.startswith("SELECT")])

    await asks(10)
    assert await asks(400) <= await asks(10) + 5


async def test_odd_titles_keep_no_problem_out_of_the_health_page(db_session, monkeypatch):
    names = {"Name": LONG, "SeriesName": LONG, "ParentIndexNumber": HUGE, "IndexNumber": -HUGE, "MediaSources": [{"Path": "/media/" + "a" * 3000}]}
    items = [{"Id": f"item-{number}", "Name": "Test Movie", "Type": "Movie", "MediaSources": [{"Path": "/media/a.mkv"}]} for number in range(5)]
    items[2] |= names

    async def get(_url, params=None, headers=None, timeout=None):
        answer = {"TotalRecordCount": len(items)} if params["Limit"] == 0 else {"Items": items}
        return SimpleNamespace(status_code=200, json=lambda: answer)

    monkeypatch.setattr(health_scan, "_load_config", AsyncMock(return_value={}))
    monkeypatch.setattr(health_scan, "get_active_media_source", AsyncMock(return_value=SOURCE))
    monkeypatch.setattr(health_scan, "get_internal_client", lambda: SimpleNamespace(get=get))
    monkeypatch.setattr(health_scan, "_load_library_map", AsyncMock(return_value={}))
    monkeypatch.setattr(health_scan, "_resolve_library", lambda *_: LONG)
    monkeypatch.setattr(health_scan, "_analyze_item", lambda *_: [{"code": "no_audio", "severity": "critical"}])

    assert (await health_scan.run_healthcheck(db_session)).get("error") is None
    db_session.expire_all()
    rows = {row.item_id: row for row in await db_session.scalars(select(HealthCheckResult))}
    assert len(rows) == 5
    odd = rows["item-2"]
    assert (len(odd.item_name), len(odd.series_name), len(odd.library_name), len(odd.file_path)) == (500, 500, 200, 2000)
    assert (odd.season_num, odd.episode_num) == (None, None)


async def test_a_length_nobody_watches_keeps_no_library_out(db_session):
    films = [film(number) for number in range(1, 4)]
    films[1]["RunTimeTicks"] = films[2]["RunTimeTicks"] = 2**63 - 1
    await read(db_session, MediaServer(films=films))
    assert (await library(db_session, "films")).runtime_ticks == films[0]["RunTimeTicks"]
    assert sorted((row.runtime_ticks or 0) for row in await titles(db_session)) == [0, 0, films[0]["RunTimeTicks"]]
