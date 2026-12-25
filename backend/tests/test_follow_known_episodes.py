"""What a series already holds the day somebody follows it is no news to them."""
import pytest

from services.portal.follows._episodes import (
    account_for,
    episodes_held,
    packed,
    unpacked,
)
from tests._follows_helpers import (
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

    assert await episodes_held(db_session, [SHOW]) == {SHOW: {(1, 1), (1, 2)}}


@pytest.mark.parametrize(("last", "held"), [
    (3, {(1, 1), (1, 2), (1, 3)}),
    (1, {(1, 1)}),
    (2024, {(1, 1)}),  # The year in the name of the file, taken for an episode.
])
async def test_a_file_holds_each_episode_it_says(db_session, last, held):
    await episodes_land(db_session, SHOW, 1, 1, last=last)

    assert (await episodes_held(db_session, [SHOW]))[SHOW] == held


def test_what_is_known_reads_back_as_it_was_written():
    episodes = {(1, 1), (1, 10), (1, 2), (0, 3)}

    assert packed(episodes) == {"0": [3], "1": [1, 2, 10]}
    assert unpacked(packed(episodes)) == episodes
