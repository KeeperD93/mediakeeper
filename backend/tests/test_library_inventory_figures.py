"""The figures of a library when the media server refuses, and when its list can be trusted."""
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import insert

from constants.libraries import SETTLED_READINGS
from core.datetimes import to_utc
from models.playback_stats import LibraryCache
from services.stats_aggregator.libraries import _listing
from tests._library_inventory_helpers import (
    HOUR,
    REFRESH,
    START,
    MediaServer,
    episode,
    film,
    library,
    pages,
    read,
    titles,
)


@pytest.fixture(autouse=True)
def two_titles_a_page(monkeypatch):
    monkeypatch.setattr(_listing, "_PAGE_SIZE", 2)


async def _known_before(db, library_id: str = "films", **counts: int) -> None:
    """A library as the version before left it: a figure per type, and no reading of its titles."""
    await db.execute(insert(LibraryCache.__table__).values(
        lib_id=library_id, name=library_id, collection_type="movies", complete_readings=None, **counts,
    ))
    await db.commit()


def _figures(row: LibraryCache) -> tuple:
    return row.total_items, row.count_movies, row.count_episodes, row.size_bytes, row.runtime_ticks


async def test_a_refusal_leaves_the_figures_as_they_were(db_session):
    server = MediaServer(films=[film(n) for n in range(5)])
    at = await read(db_session, server)
    before = _figures(await library(db_session, "films"))
    assert before[:4] == (5, 5, 0, 50)

    server.titles["films"].append(film(5))
    server.refuses = lambda params: True
    at = await read(db_session, server, at)
    row = await library(db_session, "films")
    assert _figures(row) == before
    assert to_utc(row.updated_at) == START

    # One page out of three, then one count out of five.
    server.refuses = lambda params: params.get("StartIndex") == 2
    at = await read(db_session, server, at)
    assert _figures(await library(db_session, "films")) == (6, 6, 0, *before[3:])
    server.refuses = lambda params: params["IncludeItemTypes"] == "Movie"
    server.titles["films"].append(film(6))
    await read(db_session, server, at)
    assert _figures(await library(db_session, "films"))[:4] == (7, 6, 0, 70)


@pytest.mark.parametrize(("trouble", "said"), [
    ("too slow", "Episode of library series from 0: ReadTimeout"),
    ("refused by the database", "library series not refreshed"),
])
async def test_a_library_that_fails_costs_the_others_nothing(db_session, caplog, trouble, said):
    server = MediaServer(films=[film(1)], series=[episode(1)], shows=[episode(1, series="s2")])
    at = await read(db_session, server)
    before = _figures(await library(db_session, "series"))

    def fails(params):
        if trouble == "too slow" and params["ParentId"] == "series":
            raise httpx.ReadTimeout("")
        return False
    server.refuses = fails
    server.titles["films"].append(film(9))
    server.titles["shows"].append(episode(2, series="s2"))
    server.titles["series"].append(episode(2 if trouble == "too slow" else 2**70))  # No column holds that much.
    await read(db_session, server, at)

    listed = {library_id: len(await titles(db_session, library_id=library_id)) for library_id in server.titles}
    assert listed == {"films": 2, "series": 1, "shows": 2}
    assert _figures(await library(db_session, "series")) == before
    assert said in caplog.text


@pytest.mark.parametrize("trouble", ["refused", "too slow", "cut", "a page of the proxy"])
async def test_titles_that_do_not_come_leave_the_counts(db_session, trouble, caplog):
    server = MediaServer(films=[film(n) for n in range(5)])

    def fails(params):
        if not pages(params):
            return False
        if trouble == "too slow":
            raise httpx.ReadTimeout("")
        if trouble == "cut":
            raise httpx.RemoteProtocolError("")
        return trouble == "refused" or SimpleNamespace(status_code=200, json=lambda: json.loads("<html>"))
    server.refuses = fails

    at = await read(db_session, server)
    assert _figures(await library(db_session, "films")) == (5, 5, 0, 0, 0)

    server.titles["films"].append(film(5))
    await read(db_session, server, at)
    row = await library(db_session, "films")
    assert _figures(row) == (6, 6, 0, 0, 0)
    assert (row.listed_at, row.complete_readings) == (None, 0)
    assert "films: 0 titles, incomplete: 0 ids came" in caplog.text


async def test_an_incomplete_reading_says_what_did_not_agree(db_session, caplog):
    """The only trace of it: whoever reads the log cannot ask the media server again."""
    server = MediaServer(films=[film(n) for n in range(4)])
    server.between_pages = lambda: len(server.titles["films"]) < 5 and server.titles["films"].append(film(4))

    await read(db_session, server)

    assert "films: 5 titles, incomplete: 5 ids came, announced {4, 5}" in caplog.text


async def test_a_library_that_cannot_be_read_is_known_to_exist(db_session):
    """Whoever wants every library has to be told of that one."""
    server = MediaServer(films=[film(1)])
    server.refuses = lambda params: True

    await read(db_session, server)

    row = await library(db_session, "films")
    assert (row.name, row.collection_type, row.listed_at, row.complete_readings) == ("films", "movies", None, 0)


async def test_a_library_removed_leaves_the_figures(db_session):
    server = MediaServer(films=[film(1)], old=[film(2)])
    at = await read(db_session, server)

    del server.titles["old"]
    await read(db_session, server, at)

    assert await library(db_session, "old") is None
    assert await library(db_session, "films")


async def test_no_library_at_all_takes_nothing_away(db_session):
    server = MediaServer(films=[film(1)])
    at = await read(db_session, server)

    await read(db_session, MediaServer(), at)

    assert await library(db_session, "films")
    assert [title.missed_readings for title in await titles(db_session)] == [0]


async def test_the_media_server_is_awaited_without_a_connection(db_session):
    server = MediaServer(films=[film(1)], series=[episode(1)])
    held = []
    ask = server.get

    async def watched(*args, **kwargs):
        held.append(db_session.in_transaction())
        return await ask(*args, **kwargs)
    server.get = watched

    await titles(db_session)  # The caller had read something.
    await read(db_session, server)

    assert held == [False] * 13  # The libraries, then five counts and a page for each.


async def test_a_new_library_is_trusted_after_seven_days_of_readings(db_session):
    server = MediaServer(films=[film(1)])
    at = await read(db_session, server, times=SETTLED_READINGS - 1)
    assert (await library(db_session, "films")).complete_readings == SETTLED_READINGS - 1

    server.refuses = pages
    at = await read(db_session, server, at)
    assert (await library(db_session, "films")).complete_readings == SETTLED_READINGS - 1

    server.refuses = lambda params: False
    await read(db_session, server, at)
    assert (await library(db_session, "films")).complete_readings == SETTLED_READINGS


@pytest.mark.parametrize(("known", "held", "trusted"), [
    ({"count_movies": 3}, 3, True),
    ({"count_movies": 2, "count_episodes": 1}, 4, True),
    ({"count_movies": 4}, 3, False),  # A disk is missing.
    ({"count_movies": 0, "count_episodes": 0}, 3, False),  # Refused, or never counted: that proves nothing.
])
async def test_a_library_known_before_the_update_is_trusted_from_its_second_reading_when_nothing_is_missing(
    db_session, known, held, trusted,
):
    await _known_before(db_session, **known)
    server = MediaServer(films=[film(n) for n in range(held)])

    at = await read(db_session, server)
    row = await library(db_session, "films")
    assert row.complete_readings == (SETTLED_READINGS - 1 if trusted else 1)
    assert row.count_movies == held

    await read(db_session, server, at)
    assert (await library(db_session, "films")).complete_readings == (SETTLED_READINGS if trusted else 2)


async def test_an_episode_no_file_holds_misses_no_disk(db_session):
    """The count of before had it as well."""
    await _known_before(db_session, "series", count_episodes=3)

    await read(db_session, MediaServer(series=[episode(1), episode(2, LocationType="Virtual"), episode(3)]))

    assert (await library(db_session, "series")).complete_readings == SETTLED_READINGS - 1


async def test_a_reading_that_does_not_agree_with_itself_still_tells_a_disk_is_missing(db_session):
    await _known_before(db_session, count_movies=5)

    await read(db_session, MediaServer(films=[film(1), film(2), film(2)]))

    row = await library(db_session, "films")
    assert (row.count_movies, row.complete_readings, row.listed_at) == (3, 0, None)


async def test_a_title_skipped_by_the_first_reading_is_listed_before_the_library_is_trusted(db_session):
    """One leaves and another comes between two pages: the numbers agree, and a title was not shown."""
    await _known_before(db_session, count_movies=4)
    server = MediaServer(films=[film(n) for n in range(4)])

    def replaced():
        server.titles["films"] = [*server.titles["films"][1:], film(9)]
        server.between_pages = lambda: None
    server.between_pages = replaced

    at = await read(db_session, server)
    assert (await library(db_session, "films")).complete_readings == SETTLED_READINGS - 1
    assert not await titles(db_session, item_id="f2")

    await read(db_session, server, at)
    assert (await library(db_session, "films")).complete_readings == SETTLED_READINGS
    assert await titles(db_session, item_id="f2")


async def test_the_count_of_before_only_goes_up_until_a_reading_to_compare(db_session):
    """The pages are refused while a disk is missing: the lower count would then pass for the whole.
    A higher one hides nothing, and the page shows it: the titles can stay refused for ever."""
    await _known_before(db_session, count_movies=5)
    server = MediaServer(films=[film(n) for n in range(3)])
    server.refuses = pages

    at = await read(db_session, server)
    row = await library(db_session, "films")
    assert (row.count_movies, row.complete_readings) == (5, None)

    server.titles["films"] = [film(n) for n in range(8)]
    at = await read(db_session, server, at)
    row = await library(db_session, "films")
    assert (row.count_movies, row.complete_readings) == (8, None)

    server.refuses = lambda params: False
    server.titles["films"] = [film(n) for n in range(7)]
    await read(db_session, server, at)
    row = await library(db_session, "films")
    assert (row.count_movies, row.complete_readings) == (7, 1)


async def test_a_new_library_is_no_older_for_having_failed_at_first(db_session):
    """Its count alone was kept, and the media server went on reading it meanwhile."""
    server = MediaServer(films=[film(1)])
    server.refuses = pages
    at = await read(db_session, server)

    server.refuses = lambda params: False
    server.titles["films"].append(film(2))
    await read(db_session, server, at)

    assert (await library(db_session, "films")).complete_readings == 1


async def test_the_pass_goes_on_after_an_error(db_session, caplog):
    """The next ones use the same session: nothing is left half done in it."""
    server = MediaServer(films=[film(1)])

    async def fails(db, _now):
        await titles(db)
        raise RuntimeError("no database")
    with patch(f"{REFRESH}.start_reading", fails):
        await read(db_session, server)
    assert "Error refresh_library_cache" in caplog.text
    assert not db_session.in_transaction()

    await read(db_session, server, datetime(2026, 6, 1, 13, tzinfo=UTC) + HOUR)
    assert await library(db_session, "films")
