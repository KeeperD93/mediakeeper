"""The same files in two libraries, as a 1080p and a 4K copy of one source: what was watched on one is not given to the
other while the one watched is made again, or unplugged for an hour. The libraries are read for real, hour after hour."""
from datetime import datetime, timedelta

import pytest

from constants.libraries import SETTLED_READINGS
from tests._library_inventory_helpers import HOUR, START, MediaServer, pages
from tests._library_inventory_helpers import read as read_libraries
from tests._recreated_series_helpers import (
    held,
    histoire,
    history,
    of_a_file,
    plays_of,
    story,
)
from tests._stats_recreated_helpers import _client, _movie, _run

pytestmark = pytest.mark.asyncio
TRANSLATED = "La Série d'essai"
NUMBERS = range(1, 9)
LENGTH = 60_002_500_001
# The libraries have been read for a while when something changes.
BEFORE = 6
THEN = START + BEFORE * HOUR


def _watched(**fields) -> dict:
    return held("old", NUMBERS, title=story, seconds=of_a_file, **fields)


def _copy(series_id: str = "copy", name: str = TRANSLATED, **fields) -> dict:
    return held(series_id, NUMBERS, **{"name": name, "original": "Test Series", "title": histoire, "seconds": of_a_file, **fields})


def _film(item_id: str, name: str = "Le Film d'essai") -> dict:
    return {"Id": item_id, "Type": "Movie", "Name": name, "OriginalTitle": "Test Movie", "RunTimeTicks": LENGTH}


def _seen(**fields) -> list:
    return plays_of("old", NUMBERS, title=story, seconds=of_a_file, **fields)


async def _hour(
    db, at: datetime, *, times: int = 1, fails: str = "", silent_on: str = "", unseen: tuple[dict, ...] = (), **libraries: list[dict],
) -> dict:
    """The libraries are read, then the plays relinked. ``fails``: the one that does not answer. ``silent_on``: a series the
    media server says nothing of. ``unseen``: what it holds that none of its libraries shows."""
    server = MediaServer(**{library: [
        one for title in titles for one in ([
            {**episode, "Type": "Episode", "SeriesId": title["Id"], "SeriesName": title["Name"]} for episode in title["episodes"]
        ] if "episodes" in title else [title])
    ] for library, titles in libraries.items()})
    server.refuses = lambda params: pages(params) and params["ParentId"] == fails
    there = [*(title for titles in libraries.values() for title in titles), *unseen]
    series, films = [one for one in there if "episodes" in one], [one for one in there if "episodes" not in one]
    client = _client(
        alive=[*(episode["Id"] for one in series for episode in one["episodes"]), *(film["Id"] for film in films)],
        names={one["Id"]: one["Name"] for one in series}, movies=films,
        series=[{key: value for key, value in one.items() if key != "episodes"} for one in series],
        episodes={one["Id"]: one["episodes"] for one in series},
    )
    answer = client.get.side_effect

    async def get(url, params=None, headers=None):
        if silent_on and (params or {}).get("Ids") == silent_on:
            raise TimeoutError
        return await answer(url, params=params, headers=headers)

    client.get.side_effect = get
    for hour in range(times):
        await read_libraries(db, server, at + hour * HOUR)
        out = await _run(db, client, apply=True)
    return out


async def _where(db) -> set[str]:
    return {item_id.rsplit("-", 1)[0] for item_id, _, _ in (await history(db)).values()}


@pytest.mark.parametrize("new", [_copy("new"), _copy("new", name="Test Series", title=story)], ids=["translated", "same name"])
@pytest.mark.parametrize("known", ["old", None])
async def test_the_series_made_again_is_waited_for(db_session, known, new):
    """Its library brings titles that hour, while the other is at rest. The copy is a namesake when it bears that name again."""
    copy = _copy(name=new["Name"], title=histoire)
    await _hour(db_session, START, times=BEFORE, shows=[_watched()], uhd=[copy])
    db_session.add_all(_seen(series_id=known))
    await db_session.commit()

    out = await _hour(db_session, THEN, shows=[new], uhd=[copy])
    assert (out["paired"], out["skipped_titles"]) == (0, [{"title": "Test Series", "reason": "only_a_copy", "kind": "episode", "count": 8}])
    assert await _where(db_session) == {"old"}

    assert (await _hour(db_session, THEN + HOUR, shows=[new], uhd=[copy]))["paired"] == 8
    assert await _where(db_session) == {"new"}


@pytest.mark.parametrize("fails", ["", "shows"], ids=["the disk is unplugged", "and its library does not answer"])
async def test_a_series_away_for_a_while_finds_its_plays_again(db_session, fails):
    await _hour(db_session, START, times=BEFORE, shows=[_watched()], uhd=[_copy()])
    db_session.add_all(_seen())
    await db_session.commit()

    # The copy goes on receiving episodes meanwhile.
    grown = held("copy", range(1, 10), name=TRANSLATED, original="Test Series", title=histoire, seconds=of_a_file)
    out = await _hour(db_session, THEN, times=30, fails=fails, shows=[], uhd=[grown])
    assert {line["reason"] for line in out["skipped_titles"]} == {"only_a_copy"}
    back = held("back", NUMBERS, title=story, seconds=of_a_file)
    await _hour(db_session, THEN + 30 * HOUR, shows=[back], uhd=[grown])
    assert {(name, series_id) for _, name, series_id in (await history(db_session)).values()} == {("Test Series", "back")}


@pytest.mark.parametrize("left", [{"shows": []}, {}], ids=["the series", "its library"])
async def test_once_the_libraries_forget_the_series_its_copy_takes_over(db_session, left):
    """One of the two was deleted for good."""
    await _hour(db_session, START, times=BEFORE, shows=[_watched()], uhd=[_copy()])
    db_session.add_all(_seen())
    await db_session.commit()
    await _hour(db_session, THEN, times=SETTLED_READINGS - 1, **left, uhd=[_copy()])
    assert await _where(db_session) == {"old"}
    await _hour(db_session, THEN + (SETTLED_READINGS - 1) * HOUR, **left, uhd=[_copy()])
    assert await _where(db_session) == {"copy"}


@pytest.mark.parametrize("together", [0, 1], ids=["the hour after", "both there for an hour"])
@pytest.mark.parametrize("busy", [0, 5], ids=["at once", "once its library is at rest"])
@pytest.mark.parametrize("fails", ["", "shows"], ids=["", "its former library does not answer any more"])
async def test_a_series_moved_to_another_library_is_no_copy(db_session, together, busy, fails):
    """It came when the other left. A reading can take ten minutes more than an hour."""
    await _hour(db_session, START, times=BEFORE, shows=[_watched()], uhd=[])
    db_session.add_all(_seen())
    await db_session.commit()
    arrived = [held(f"other{hour}", (1,), name=f"Other Series {hour}", seconds=lambda n: 1300.5 + n) for hour in range(1 + busy)]
    at = THEN
    for hour in range(3 + busy):
        await _hour(
            db_session, at, fails=fails if hour >= together else "", shows=[_watched()] if hour < together else [],
            uhd=[_copy("new"), *arrived[:1 + hour]],
        )
        at += HOUR + timedelta(minutes=10)
    assert await _where(db_session) == {"new"}


async def test_a_copy_that_bears_the_id_played_is_the_one(db_session):
    """It was there before the episodes watched left, but only their ids changed."""
    await _hour(db_session, START, times=BEFORE, shows=[_watched()], uhd=[_copy()])
    db_session.add_all(_seen(series_id="copy"))
    await db_session.commit()
    assert (await _hour(db_session, THEN, shows=[], uhd=[_copy()]))["paired"] == 8


@pytest.mark.parametrize("left", [range(9, 20), NUMBERS], ids=["others are left", "better files came"])
async def test_what_was_deleted_from_a_series_that_stays_is_not_given_to_a_copy_of_it(db_session, left):
    """The copy came since: nothing but the series played tells that it is one."""
    stays = held("old", left, title=story, seconds=lambda n: of_a_file(n) + 90)
    for episode in stays["episodes"]:
        episode["Id"] = f"since-{episode['Id']}"
    await _hour(db_session, START, times=BEFORE, shows=[_watched()], uhd=[])
    db_session.add_all(_seen(series_id="old"))
    await db_session.commit()
    await _hour(db_session, THEN, times=3, shows=[stays], uhd=[_copy(name="Test Series")])
    assert "copy" not in await _where(db_session)


@pytest.mark.parametrize("read_so_far", [range(1, 9), range(1, 4)], ids=["whole", "three episodes"])
async def test_a_series_its_library_still_reads_is_a_doubt(db_session, read_so_far):
    """Left aside for months, the plays are of one the libraries forgot: nothing tells which of the two it is."""
    mine = held("mine", read_so_far, name=TRANSLATED, original="Test Series", title=histoire, seconds=of_a_file)
    await _hour(db_session, START, times=BEFORE, shows=[], uhd=[_copy()])
    db_session.add_all(_seen())
    await db_session.commit()
    for hour in range(3):
        arrived = held(f"other{hour}", (1,), name=f"Other Series {hour}", seconds=lambda n: 1300.5 + n)
        assert (await _hour(db_session, THEN + hour * HOUR, shows=[mine, arrived], uhd=[_copy()]))["paired"] == 0


async def test_two_episodes_as_long_are_no_doubt(db_session):
    """Any series of a library that is still read can hold them by chance."""
    await _hour(db_session, START, times=BEFORE, shows=[], uhd=[_copy()])
    db_session.add_all(_seen())
    await db_session.commit()
    other = held("other", (1, 2), name="Other Series", title=histoire, seconds=of_a_file)
    assert (await _hour(db_session, THEN, shows=[other], uhd=[_copy()]))["paired"] == 8


@pytest.mark.parametrize(("silent_on", "where"), [("", "new"), ("forgotten", "old")], ids=["it says so", "it does not answer"])
async def test_what_the_server_forgot_holds_nothing_back(db_session, silent_on, where):
    """A library that does not answer any more goes on holding a series made again since in another."""
    await _hour(db_session, START, times=BEFORE, shows=[_copy("forgotten")], uhd=[])
    db_session.add_all(_seen())
    await db_session.commit()
    await _hour(db_session, THEN, times=2, fails="shows", silent_on=silent_on, shows=[], uhd=[_copy("new")])
    assert await _where(db_session) == {where}


@pytest.mark.parametrize("away", [0, 1, 30], ids=["made again at once", "an hour after", "a day after"])
async def test_a_film_made_again_is_waited_for(db_session, away):
    """Its new id keeps the day of the former: that day alone would make a copy of it."""
    copy = _film("copy")
    await _hour(db_session, START, times=BEFORE, films=[_film("old", "Test Movie")], films_uhd=[copy])
    db_session.add(_movie("k1", "old", runtime=LENGTH))
    await db_session.commit()

    if away:
        out = await _hour(db_session, THEN, times=away, films=[], films_uhd=[copy])
        assert out["skipped_titles"] == [{"title": "Test Movie", "reason": "only_a_copy", "kind": "movie", "count": 1}]
    out = await _hour(db_session, THEN + away * HOUR, films=[_film("new")], films_uhd=[copy])
    assert (out["paired"], out["skipped_titles"][0]["reason"]) == (0, "movie_not_found")
    await _hour(db_session, THEN + (away + 1) * HOUR, films=[_film("new")], films_uhd=[copy])
    assert await _where(db_session) == {"new"}


async def test_a_copy_of_a_film_takes_over_once_the_libraries_forget_it(db_session):
    await _hour(db_session, START, times=BEFORE, films=[_film("old", "Test Movie")], films_uhd=[_film("copy")])
    db_session.add(_movie("k1", "old", runtime=LENGTH))
    await db_session.commit()
    await _hour(db_session, THEN, times=SETTLED_READINGS - 1, films=[], films_uhd=[_film("copy")])
    assert await _where(db_session) == {"old"}
    await _hour(db_session, THEN + (SETTLED_READINGS - 1) * HOUR, films=[], films_uhd=[_film("copy")])
    assert await _where(db_session) == {"copy"}


@pytest.mark.parametrize("gone", [[], [_film("old", "Test Movie")]], ids=["forgotten", "remembered"])
async def test_a_film_no_library_shows_is_a_doubt_as_well(db_session, gone):
    """The search gives two of them, and only one is in a library that is read."""
    await _hour(db_session, START, times=BEFORE, films=gone, films_uhd=[_film("copy")])
    db_session.add(_movie("k1", "old", runtime=LENGTH))
    await db_session.commit()
    out = await _hour(db_session, THEN, times=3, films=[], films_uhd=[_film("copy")], unseen=(_film("mine"),))
    assert (out["paired"], out["skipped_titles"][0]["reason"]) == (0, "movie_not_found")
