"""The titles of each library, reading after reading: what is written, and above all what stays."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, func, select

from constants.libraries import SETTLED_READINGS
from core.datetimes import to_utc
from models.library_title import LibraryTitle
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.stats_aggregator.libraries import _inventory, _listing
from services.title_evidence import plain
from tests._library_inventory_helpers import (
    HOUR,
    SECOND,
    START,
    MediaServer,
    episode,
    film,
    library,
    pages,
    read,
    titles,
)

WEEK = SETTLED_READINGS


@pytest.fixture(autouse=True)
def two_titles_at_a_time(monkeypatch):
    monkeypatch.setattr(_listing, "_PAGE_SIZE", 2)
    monkeypatch.setattr(_inventory, "_AT_ONCE", 2)


async def _missed(db) -> dict[str, int]:
    return {title.name: title.missed_readings for title in await titles(db)}


async def test_a_film_and_an_episode_are_kept_as_the_media_server_tells_them(db_session):
    server = MediaServer(films=[film(1)], series=[episode(2, SeriesName="Été : 24 h", IndexNumberEnd=3)])

    await read(db_session, server)

    [story, movie] = await titles(db_session)
    assert (movie.library_id, movie.item_id, movie.item_type, movie.name, movie.runtime_ticks) == (
        "films", "f1", "Movie", "Test Movie 1", 6007 * SECOND,
    )
    assert (movie.series_id, movie.series_key, movie.season_number, movie.released_at) == (None, None, None, None)
    assert (story.series_id, story.series_key) == ("s1", "ete24h")
    assert (story.season_number, story.episode_number, story.last_episode_number) == (1, 2, 3)
    assert to_utc(story.released_at) == datetime(2010, 3, 1, tzinfo=UTC)
    assert {(to_utc(title.arrived_at), title.missed_readings) for title in (story, movie)} == {(START, 0)}


async def test_an_episode_without_a_release_date_came_out_when_it_was_added(db_session):
    added = "2026-05-02T10:00:00.1234567Z"
    server = MediaServer(series=[episode(1, PremiereDate=None, DateCreated=added), episode(2, PremiereDate="?")])

    await read(db_session, server)

    dates = [to_utc(title.released_at) for title in await titles(db_session)]
    assert dates == [datetime(2026, 5, 2, 10, 0, 0, 123456, tzinfo=UTC), None]


async def test_an_episode_no_file_holds_is_no_title_but_was_counted(db_session):
    server = MediaServer(series=[episode(1), episode(2, LocationType="Virtual"), episode(3)])

    await read(db_session, server)

    assert [title.episode_number for title in await titles(db_session)] == [1, 3]
    assert (await library(db_session, "series")).listed_at


async def test_only_libraries_with_titles_of_their_own_are_listed(db_session):
    server = MediaServer(films=[film(1)], boxes=[film(1)], both=[film(2), episode(1)])
    server.types |= {"boxes": "boxsets", "both": None}

    await read(db_session, server)

    assert {title.library_id for title in await titles(db_session)} == {"films", "both"}
    assert (await library(db_session, "boxes")).listed_at is None


@pytest.mark.parametrize(("said", "kept"), [
    ("Test\x00 Movie", "Test Movie"),
    ("Test Movie \ud83d", "Test Movie "),  # Half of an emoji.
    (None, ""),
    ("é" * 600, "é" * 500),
])
async def test_a_name_the_database_would_refuse_holds_nobody_back(db_session, said, kept):
    server = MediaServer(films=[film(1)], series=[episode(1)])
    at = await read(db_session, server)

    server.titles["films"] += [film(2), film(3, Name=said)]
    server.titles["series"].append(episode(2, Name=said, SeriesName=f"{said}s1"))
    await read(db_session, server, at)

    names = {title.item_id: title.name for title in await titles(db_session)}
    assert names == {"f1": "Test Movie 1", "f2": "Test Movie 2", "f3": kept, "s1-1-1": "Story 1 1", "s1-1-2": kept}
    assert (await library(db_session, "films")).count_movies == 3


@pytest.mark.parametrize("trouble", ["page refused", "one more", "one less", "one twice"])
async def test_a_reading_that_misses_something_takes_nothing_away(db_session, trouble):
    films = [film(n) for n in range(6)]
    server = MediaServer(films=list(films))
    at = await read(db_session, server)

    server.titles["films"] = [film(7), *films[:4]]  # The last two are gone, and the reading is not to be trusted.
    if trouble == "page refused":
        server.refuses = lambda params: params.get("StartIndex") == 4
    elif trouble == "one twice":
        server.titles["films"].insert(1, film(7))
    else:
        change = {"one more": lambda: server.titles["films"].append(film(9)), "one less": lambda: server.titles["films"].pop()}
        server.between_pages = lambda: len(server.titles["films"]) == 5 and change[trouble]()
    await read(db_session, server, at)

    missed = await _missed(db_session)
    assert set(missed.values()) == {0}
    assert {"Test Movie 7", "Test Movie 4", "Test Movie 5"} <= missed.keys()
    assert to_utc((await library(db_session, "films")).listed_at) == START


async def test_what_an_unplugged_disk_held_stays_for_seven_days_of_readings(db_session):
    films = [film(n) for n in range(4)]
    server = MediaServer(films=films)
    at = await read(db_session, server)

    server.titles["films"] = films[:1]
    at = await read(db_session, server, at, times=WEEK - 1)
    assert await _missed(db_session) == {"Test Movie 0": 0} | {f"Test Movie {n}": WEEK - 1 for n in (1, 2, 3)}

    server.titles["films"] = films[:2]  # One is back with a day to spare.
    await read(db_session, server, at)
    assert await _missed(db_session) == {"Test Movie 0": 0, "Test Movie 1": 0}


async def test_a_library_that_answers_empty_keeps_its_titles(db_session):
    films = [film(n) for n in range(3)]
    server = MediaServer(films=films)
    at = await read(db_session, server)

    server.titles["films"] = []
    at = await read(db_session, server, at)
    assert await _missed(db_session) == {f"Test Movie {n}": 1 for n in range(3)}

    server.titles["films"] = films
    await read(db_session, server, at)
    assert await _missed(db_session) == {f"Test Movie {n}": 0 for n in range(3)}


async def test_a_server_that_keeps_restarting_makes_no_week_of_an_evening(db_session):
    server = MediaServer(films=[film(1), film(2)], old=[film(3)])
    at = await read(db_session, server)
    server.titles = {"films": [film(1)]}

    for start in range(WEEK + 10):
        await read(db_session, server, at + timedelta(seconds=10 * start))

    # Only the first counted, for the library that is no more as well.
    assert await _missed(db_session) == {"Test Movie 1": 0, "Test Movie 2": 1, "Test Movie 3": 1}


async def test_a_server_that_restarts_every_twenty_minutes_counts_one_reading_an_hour(db_session):
    """Neither more, nor none: a reading that does not count puts off no other."""
    server = MediaServer(films=[film(1), film(2)])
    at = await read(db_session, server)
    server.titles["films"].pop()

    for restart in range(7):
        await read(db_session, server, at + timedelta(minutes=20 * restart))

    assert await _missed(db_session) == {"Test Movie 1": 0, "Test Movie 2": 3}
    assert (await library(db_session, "films")).complete_readings == 4


async def test_a_library_removed_misses_nothing_while_no_other_can_be_read(db_session):
    """The media server refuses the pages of the rest, and the container restarts every minute."""
    server = MediaServer(films=[film(1)], old=[film(2)])
    at = await read(db_session, server)
    del server.titles["old"]
    server.refuses = pages

    for restart in range(5):
        await read(db_session, server, at + timedelta(minutes=restart))
    assert await _missed(db_session) == {"Test Movie 1": 0, "Test Movie 2": 0}

    server.refuses = lambda params: False
    await read(db_session, server, at + HOUR)
    assert await _missed(db_session) == {"Test Movie 1": 0, "Test Movie 2": 1}


async def test_neither_a_wrong_clock_nor_a_week_switched_off_makes_seven_days(db_session):
    server = MediaServer(films=[film(1), film(2)])
    await read(db_session, server)
    server.titles["films"].pop()

    # Three days ahead, set right, then a month later.
    for moment in (START + timedelta(days=3), START + HOUR, START + timedelta(days=30)):
        await read(db_session, server, moment)

    assert await _missed(db_session) == {"Test Movie 1": 0, "Test Movie 2": 3}


async def test_readings_made_with_a_clock_years_behind_count_for_nothing(db_session):
    server = MediaServer(films=[film(1), film(2)])
    await read(db_session, server)
    server.titles["films"].pop()

    await read(db_session, server, datetime(2000, 1, 1, tzinfo=UTC), times=3)

    assert await _missed(db_session) == {"Test Movie 1": 0, "Test Movie 2": 0}
    known = await library(db_session, "films")
    assert (to_utc(known.listed_at), known.complete_readings, known.quiet_readings) == (START, 1, 0)


async def test_the_titles_of_a_library_removed_stay_as_long(db_session):
    server = MediaServer(series=[episode(1)], others=[episode(1, series="s2")])
    at = await read(db_session, server)

    # Removed, then made again under another id while the media server reads it.
    del server.titles["series"]
    server.titles["again"], server.types["again"] = [], "tvshows"
    at = await read(db_session, server, at, times=WEEK - 1)
    assert [(title.library_id, title.missed_readings) for title in await titles(db_session, series_id="s1")] == [("series", WEEK - 1)]
    assert await library(db_session, "series") is None

    await read(db_session, server, at)
    assert {title.library_id for title in await titles(db_session)} == {"others"}


async def test_a_library_that_becomes_one_of_another_kind_lets_go_of_its_titles(db_session):
    """Nothing reads them any more. Back to its kind within the week, it has lost none."""
    server = MediaServer(films=[film(1)], home=[film(2)])
    server.types["home"] = None
    at = await read(db_session, server)

    server.types["home"] = "homevideos"
    at = await read(db_session, server, at, times=WEEK - 1)
    assert await _missed(db_session) == {"Test Movie 1": 0, "Test Movie 2": WEEK - 1}
    server.types["home"] = None
    at = await read(db_session, server, at)
    assert await _missed(db_session) == {"Test Movie 1": 0, "Test Movie 2": 0}

    server.types["home"] = "homevideos"
    await read(db_session, server, at, times=WEEK)
    assert await _missed(db_session) == {"Test Movie 1": 0}


async def test_a_library_renamed_changes_nothing_else(db_session):
    server = MediaServer(films=[film(1)])
    at = await read(db_session, server)
    before = [title.id for title in await titles(db_session)]

    server.names["films"] = "Another name"
    await read(db_session, server, at)

    assert [title.id for title in await titles(db_session)] == before
    row = await library(db_session, "films")
    assert (row.name, row.complete_readings) == ("Another name", 2)


async def test_names_that_did_not_change_are_not_picked_apart(db_session, monkeypatch):
    """Tens of thousands of them every hour, while everybody else waits."""
    server = MediaServer(films=[film(n) for n in range(5)])
    for number in range(5):
        db_session.add(EmbyTmdbIndex(emby_item_id=f"f{number}", tmdb_id=70 + number, media_type="movie", title=f"Test Movie {number}"))
    await db_session.commit()
    at = await read(db_session, server)
    asked = []
    monkeypatch.setattr(_inventory, "plain", lambda name: asked.append(name) or plain(name))

    await read(db_session, server, at)
    assert asked == []

    server.titles["films"][0]["Name"] = "Test Movie n° 0"
    await read(db_session, server, at + HOUR)
    assert set(asked) == {"Test Movie 0", "Test Movie n° 0"}


async def test_nothing_is_written_when_nothing_changed(db_session):
    server = MediaServer(films=[film(n) for n in range(3)], series=[episode(1), episode(2)])
    db_session.add(EmbyTmdbIndex(emby_item_id="s1", tmdb_id=77, media_type="tv", title="Test Series s1"))
    await db_session.commit()
    at = await read(db_session, server, times=2)
    written = []
    engine = db_session.bind.sync_engine

    def note(_conn, _cursor, statement, *_):
        if statement.startswith(("INSERT INTO library_titles", "UPDATE library_titles SET item_id")):
            written.append(statement)
    event.listen(engine, "before_cursor_execute", note)
    try:
        await read(db_session, server, at)
        assert written == []
        server.titles["films"][0]["Name"] = "test movie 0 !"
        await read(db_session, server, at + HOUR)
        assert len(written) == 1
    finally:
        event.remove(engine, "before_cursor_execute", note)
    assert await db_session.scalar(select(func.count()).select_from(LibraryTitle)) == 5
