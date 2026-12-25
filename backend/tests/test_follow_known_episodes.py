"""What a series already holds the day somebody follows it is no news to them."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.follows._episodes import (
    account_for,
    episodes_held,
    packed,
    unpacked,
)
from tests._follows_helpers import (
    HOUR,
    READ_AT,
    SHOW,
    episodes_land,
    in_library,
    known_episodes,
    library_read,
)


async def _followed(db) -> dict | None:
    await account_for(db, SHOW)
    await db.commit()
    return await known_episodes(db)


async def test_the_episodes_already_there_are_known(db_session):
    await in_library(db_session, SHOW, "tv")
    await episodes_land(db_session, SHOW, 1, 2, 1)
    await episodes_land(db_session, SHOW, 2, 1)
    await episodes_land(db_session, SHOW + 1, 1, 7)

    assert await _followed(db_session) == {"1": [1, 2], "2": [1]}


async def test_a_series_that_is_not_there_has_none(db_session):
    await library_read(db_session)

    assert await _followed(db_session) == {}


async def test_episodes_there_but_not_listed_yet_are_left_unknown(db_session):
    """The index sees a series within minutes, its episodes are listed within the hour."""
    await library_read(db_session)
    await in_library(db_session, SHOW, "tv")

    assert await _followed(db_session) is None


async def _there_since(db, long: timedelta) -> None:
    """The index has shown the series for that long when its library is read in full."""
    await library_read(db)
    await in_library(db, SHOW, "tv")
    await db.execute(update(LibraryCache).values(listed_at=READ_AT))
    await db.execute(update(EmbyTmdbIndex).values(updated_at=READ_AT - long))
    await db.commit()


@pytest.mark.parametrize(("long", "known"), [(timedelta(minutes=5), None), (HOUR, {}), (timedelta(days=9), {})])
async def test_a_series_whose_library_was_read_since_without_an_episode_holds_none(db_session, long, known):
    """Its folder was made in advance, or its episodes were deleted: the next ones will be news."""
    await _there_since(db_session, long)

    assert await _followed(db_session) == known


@pytest.mark.parametrize(("collection_type", "known"), [("movies", {}), ("tvshows", None), (None, None)])
async def test_a_library_never_read_in_full_can_hold_its_episodes(db_session, collection_type, known):
    """Unless it is one of films."""
    await _there_since(db_session, HOUR)
    db_session.add(LibraryCache(lib_id="other", name="Other", collection_type=collection_type))
    await db_session.commit()

    assert await _followed(db_session) == known


async def test_episodes_listed_before_they_can_be_told_apart_are_left_unknown(db_session):
    """The media server names their series in another way than the index does, for now."""
    await _there_since(db_session, HOUR)
    await episodes_land(db_session, None, 1, 1, 2)
    await db_session.execute(update(LibraryTitle).values(series_id=f"tv-{SHOW}"))

    assert await _followed(db_session) is None


@pytest.mark.parametrize(("scanned", "known"), [(None, None), (READ_AT, {})])
async def test_a_series_the_index_has_not_got_to_can_be_there(db_session, scanned, known):
    """A new installation lists its episodes an hour or two before the first full scan of its titles."""
    await episodes_land(db_session, None, 1, 1, 2)
    await in_library(db_session, SHOW + 1, "tv")
    await db_session.execute(update(EmbyTmdbIndex).values(enriched_at=scanned))

    assert await _followed(db_session) == known


@pytest.mark.parametrize(("ago", "known"), [(HOUR, None), (timedelta(days=2), {"1": [1, 2]})])
async def test_a_library_read_by_halves_is_waited_for_a_while(db_session, ago, known):
    """The rest of its old episodes comes with the next reading, or never: one page can stay silent."""
    await episodes_land(db_session, SHOW, 1, 1, 2, at=datetime.now(UTC) - ago)
    await db_session.execute(update(LibraryCache).values(complete_readings=None))

    assert await _followed(db_session) == known


async def test_nothing_is_known_before_the_first_reading_of_the_libraries(db_session):
    assert await _followed(db_session) is None


async def test_a_series_somebody_follows_already_keeps_what_is_known(db_session):
    await library_read(db_session)
    await _followed(db_session)
    await episodes_land(db_session, SHOW, 1, 1)

    assert await _followed(db_session) == {}


async def test_the_same_episode_in_two_libraries_is_one(db_session):
    for library in ("series", "series-4k"):
        await episodes_land(db_session, SHOW, 1, 1, 2, library=library)

    assert (await episodes_held(db_session, [SHOW]))[SHOW].keys() == {(1, 1), (1, 2)}


@pytest.mark.parametrize(("last", "held"), [
    (3, {(1, 1), (1, 2), (1, 3)}),
    (1, {(1, 1)}),
    (2024, {(1, 1)}),  # The year in the name of the file, taken for an episode.
])
async def test_a_file_holds_each_episode_it_says(db_session, last, held):
    await episodes_land(db_session, SHOW, 1, 1, last=last)

    assert (await episodes_held(db_session, [SHOW]))[SHOW].keys() == held


def test_what_is_known_reads_back_as_it_was_written():
    episodes = {(1, 1), (1, 10), (1, 2), (0, 3)}

    assert packed(episodes) == {"0": [3], "1": [1, 2, 10]}
    assert unpacked(packed(episodes)) == episodes
