"""What the page of the libraries shows of a pass that is not over, or that brought nothing."""
import asyncio

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import LibraryCache, PlaybackSession
from services.stats_aggregator.libraries import (
    get_libraries_stats,
    refresh_library_cache,
)
from services.stats_collector._cache import _item_lib_cache
from tests._library_inventory_helpers import (
    START,
    MediaServer,
    answering,
    asks_which_it_is,
    dealt_anew,
    episode,
    film,
    library,
    pages,
    read,
)
from tests._postgres_database import needs_postgres
from tests._stats_library_helpers import _session


async def _shown(db, server: MediaServer) -> dict[str, tuple]:
    """The page, opened while ``server`` answers: titles and size of each library."""
    with answering(server) as clock:
        clock.now.return_value = START
        return {one["name"]: (one["total_items"], one["size_bytes"]) for one in await get_libraries_stats(db)}


async def _while_titles_are_awaited(db, server: MediaServer, visit) -> None:
    """Run ``visit`` in the middle of a pass: the counts of a library came, its first titles did not."""
    asked, visited, ask = asyncio.Event(), asyncio.Event(), server.get

    async def slow(url, params=None, **more):
        if params and pages(params) and not asked.is_set():
            asked.set()
            await visited.wait()
        return await ask(url, params=params, **more)

    async def alone():
        async with AsyncSession(db.bind, expire_on_commit=False) as session:
            await refresh_library_cache(session)

    with answering(server) as clock:
        clock.now.return_value = START
        server.get = slow
        async with asyncio.timeout(60):
            running = asyncio.create_task(alone())
            await asked.wait()
            async with AsyncSession(db.bind, expire_on_commit=False) as session:
                await visit(session)
            visited.set()
            await running


async def test_a_library_nothing_is_known_of_is_not_shown_as_empty(db_session):
    server = MediaServer(films=[film(1)], series=[episode(1)])
    server.refuses = lambda params: params["ParentId"] == "series"
    at = await read(db_session, server)
    assert await library(db_session, "series")

    assert await _shown(db_session, server) == {"films": (1, 10)}

    server.refuses = pages  # Its counts are something: the size is what is missing.
    await read(db_session, server, at)
    assert await _shown(db_session, server) == {"films": (1, 10), "series": (1, 0)}


async def test_the_page_reads_the_libraries_when_nothing_is_known_of_any(db_session):
    server = MediaServer(films=[film(1), film(2)])
    server.refuses = lambda params: True
    await read(db_session, server)
    assert await library(db_session, "films")

    server.refuses = lambda params: False
    assert await _shown(db_session, server) == {"films": (2, 20)}


async def _played(db, *plays: tuple[str, str, str | None]) -> None:
    """The name of the library a title was played in, and its id when it was kept."""
    for item_id, name, library_id in plays:
        play = _session(f"k-{item_id}", item_id, name)
        play.library_id = library_id
        db.add(play)
    await db.commit()


async def _kept_in(db) -> dict[str, tuple[str, str | None]]:
    """The name and the id of the library each title was played in."""
    plays = await db.execute(select(PlaybackSession.item_id, PlaybackSession.library_name, PlaybackSession.library_id))
    return {item_id: (name, library_id) for item_id, name, library_id in plays}


async def test_a_library_renamed_keeps_its_plays_on_the_page_while_its_titles_are_read(db_session):
    """Those of a title gone since, or recorded before the id was kept, as well."""
    server = MediaServer(films=[film(1)])
    await read(db_session, server)
    await _played(db_session, ("f1", "films", "films"), ("gone", "films", "films"), ("old", "films", None))
    server.names["films"] = "Test Cinema"
    shown, ask = [], server.get

    async def watched(url, params=None, **more):
        assert not db_session.in_transaction()
        if params and pages(params):
            shown.extend((one["name"], one["total_plays"]) for one in await get_libraries_stats(db_session))
            await db_session.commit()
        return await ask(url, params=params, **more)
    server.get = watched
    await read(db_session, server)

    # Its former name until the media server says it is the same library, never one without its plays.
    assert shown == [("films", 3), ("Test Cinema", 3)]


async def test_a_play_that_only_has_a_name_two_libraries_bear_follows_neither(db_session):
    """« Series » becomes « Shows », and « Films » takes its name."""
    server = MediaServer(films=[film(1)], series=[episode(1)], other=[film(2)])
    server.names = {"films": "Films", "series": "Series", "other": "Other"}
    at = await read(db_session, server)
    await _played(
        db_session, ("s1", "Series", "series"), ("either", "Series", None), ("either too", "Series", "made again since"),
        ("f1", "Films", "films"), ("f2", "Other", "other"),
    )

    server.names |= {"films": "Series", "series": "Shows"}
    await read(db_session, server, at)

    assert await _kept_in(db_session) == {
        "s1": ("Shows", "series"), "either": ("Series", None), "either too": ("Series", "made again since"),
        "f1": ("Series", "films"), "f2": ("Other", "other"),
    }


@pytest.mark.parametrize(("name", "library_id"), [
    ("Films & Co", None),  # Recorded before the id was kept.
    ("Films & Co", "before"),  # In the library this one was made again from.
    ("filmsetco", None),  # Under the name of its folder, which the page takes for it.
])
async def test_a_play_that_only_has_a_name_follows_the_library_the_page_shows_it_in(db_session, name, library_id):
    """An id it had before stays: an XP bonus can have been limited to that library."""
    server = MediaServer(films=[film(1)], other=[film(2)])
    server.names["films"] = "Films & Co"
    at = await read(db_session, server)
    await _played(db_session, ("gone", name, library_id), ("elsewhere", "Archives", library_id))

    server.names["films"] = "Test Cinema"
    await read(db_session, server, at)

    assert await _kept_in(db_session) == {"gone": ("Test Cinema", library_id or "films"), "elsewhere": ("Archives", library_id)}


async def test_a_play_recorded_under_the_former_name_of_its_library_bears_the_one_it_has(db_session):
    """The collector remembers where a title is until it restarts, and another library can have that name by now."""
    server = MediaServer(films=[film(1)], other=[film(2)])
    server.names = {"films": "Films HD", "other": "Films"}
    at = await read(db_session, server)
    await _played(db_session, ("f1", "Films", "films"), ("f2", "Films", "other"))

    await read(db_session, server, at)

    assert await _kept_in(db_session) == {"f1": ("Films HD", "films"), "f2": ("Films", "other")}


def _under_the_ids_of_others(*items: dict) -> list[dict]:
    return [{**item, "Id": {"f1": "s1-1-1", "s1-1-1": "f1"}.get(item["Id"], item["Id"])} for item in items]


def _under_the_same_ids(*items: dict) -> list[dict]:
    return list(items)


def _installed_again(server: MediaServer, dealt=dealt_anew) -> None:
    """Its libraries were created in the other order: each has the id the other had."""
    server.titles = {"films": dealt(*server.titles["series"]), "series": dealt(*server.titles["films"])}
    server.types = {"films": "tvshows", "series": "movies"}
    server.names = {"films": "Shows", "series": "Cinema"}


@pytest.mark.parametrize("dealt", [dealt_anew, _under_the_ids_of_others, _under_the_same_ids])
@pytest.mark.parametrize("id_kept", [True, False])
async def test_a_library_given_the_id_of_another_takes_none_of_its_plays(db_session, monkeypatch, id_kept, dealt):
    """An id says nothing any more once the media server is installed again; the name a play has is right."""
    monkeypatch.setitem(_item_lib_cache, "f1", ("films", "films"))
    server = MediaServer(films=[film(1), film(2)], series=[episode(1)])
    at = await read(db_session, server)
    await _played(db_session, *((item_id, name, name if id_kept else None) for item_id, name in (("f1", "films"), ("s1-1-1", "series"))))

    _installed_again(server, dealt)
    await read(db_session, server, at, times=2)

    assert await _kept_in(db_session) == {"f1": ("films", None), "s1-1-1": ("series", None)}
    assert (await library(db_session, "films")).complete_readings == 2  # Judged as the new one it is.
    assert not _item_lib_cache  # The collector asks again where a title is.


async def test_a_library_given_the_id_of_one_deleted_before_takes_none_of_its_plays(db_session):
    server = MediaServer(films=[film(1)], old=[episode(1)])
    at = await read(db_session, server)
    plays = {"f1": ("films", "films"), "s1-1-1": ("old", "old"), "unplaced": (None, "old")}
    await _played(db_session, *((item_id, *where) for item_id, where in plays.items()))
    del server.titles["old"]
    at = await read(db_session, server, at)
    assert await _kept_in(db_session) == plays

    server.titles["old"], server.names["old"] = [episode(1, series="s2")], "Kids"
    await read(db_session, server, at)

    assert await _kept_in(db_session) == {"f1": ("films", "films"), "s1-1-1": ("old", None), "unplaced": (None, None)}


async def test_a_library_whose_titles_were_never_listed_is_not_known_by_its_id(db_session):
    """The media server is installed again on the day of the update."""
    db_session.add(LibraryCache(lib_id="films", name="Films", collection_type="movies"))
    await _played(db_session, ("f1", "Films", "films"), ("old", "Films", None))
    server = MediaServer(films=[film(1)], series=[episode(1)])

    _installed_again(server)
    await read(db_session, server)

    assert await _kept_in(db_session) == {"f1": ("Films", None), "old": ("Films", None)}


async def test_a_library_renamed_is_known_by_most_of_its_titles(db_session):
    server = MediaServer(films=[film(1), film(2), film(3)])
    at = await read(db_session, server)
    await _played(db_session, ("f1", "films", "films"))

    server.titles["films"] = [film(2), film(3), film(4)]
    server.names["films"] = "Cinema"
    await read(db_session, server, at)

    assert await _kept_in(db_session) == {"f1": ("Cinema", "films")}


async def test_a_new_name_waits_until_the_media_server_says_which_library_bears_it(db_session):
    server = MediaServer(films=[film(1)], series=[episode(1)])
    at = await read(db_session, server)
    await _played(db_session, ("f1", "films", "films"))

    _installed_again(server)
    server.refuses = asks_which_it_is
    at = await read(db_session, server, at)
    assert (await library(db_session, "films")).name == "films"
    assert await _kept_in(db_session) == {"f1": ("films", "films")}

    server.refuses = lambda params: False
    await read(db_session, server, at)
    assert (await library(db_session, "films")).name == "Shows"
    assert await _kept_in(db_session) == {"f1": ("films", None)}


async def test_the_libraries_are_read_before_any_play_is_asked_about(db_session, caplog):
    """There can be thousands of them, each a question to the media server; and nothing is lost when they fail."""
    async def fails(db):
        assert not db.in_transaction()
        assert (await library(db, "films")).count_movies == 1
        await db.execute(text("SELECT nothing FROM nowhere"))
    server = MediaServer(films=[film(1)])

    with answering(server, repair=fails) as clock:
        clock.now.return_value = START
        await refresh_library_cache(db_session)

    assert not db_session.in_transaction()
    assert (await library(db_session, "films")).count_movies == 1
    assert "SELECT nothing" in caplog.text


@needs_postgres
async def test_the_page_opened_during_the_first_pass_shows_no_library_empty(db_session):
    server = MediaServer(films=[film(1), film(2)], series=[episode(1)])
    shown = []

    async def visit(db):
        shown.extend((one["name"], one["total_items"], one["size_bytes"]) for one in await get_libraries_stats(db))
    await _while_titles_are_awaited(db_session, server, visit)

    assert shown == [("films", 2, 20), ("series", 1, 10)]
