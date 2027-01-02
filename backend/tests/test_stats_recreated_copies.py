"""The same files in two libraries, as a 1080p and a 4K copy of one source: what was watched on one is not given to the
other while the one watched is made again, or unplugged for an hour. The libraries are read for real, hour after hour."""
from datetime import timedelta

import pytest

from constants.libraries import SETTLED_READINGS
from tests._library_inventory_helpers import HOUR, START
from tests._recreated_copies_helpers import (
    BEFORE,
    NUMBERS,
    THEN,
    TRANSLATED,
    a_copy,
    a_film,
    an_hour,
    film_seen,
    homes,
    seen,
    watched,
)
from tests._recreated_series_helpers import (
    held,
    histoire,
    history,
    of_a_file,
    plays_of,
    story,
)

pytestmark = pytest.mark.asyncio


@pytest.mark.parametrize("new", [a_copy("new"), a_copy("new", name="Test Series", title=story)], ids=["translated", "same name"])
@pytest.mark.parametrize("known", ["old", None])
async def test_the_series_made_again_is_waited_for(db_session, known, new):
    """Its library brings titles that hour, while the other is at rest. The copy is a namesake when it bears that name again."""
    copy = a_copy(name=new["Name"], title=histoire)
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[copy])
    db_session.add_all(seen(series_id=known))
    await db_session.commit()

    out = await an_hour(db_session, THEN, shows=[new], uhd=[copy])
    assert (out["paired"], out["skipped_titles"]) == (0, [{"title": "Test Series", "reason": "only_a_copy", "kind": "episode", "count": 8}])
    assert await homes(db_session) == {"old"}

    assert (await an_hour(db_session, THEN + HOUR, shows=[new], uhd=[copy]))["paired"] == 8
    assert await homes(db_session) == {"new"}


async def test_a_copy_of_its_name_that_has_few_of_its_files_does_not_hold_it_back(db_session):
    """They are too few to tell that it is the one, and it was there beside it."""
    few = held("few", range(1, 3), seconds=of_a_file)
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[few])
    db_session.add_all(seen())
    await an_hour(db_session, THEN, times=2, shows=[a_copy("new")], uhd=[few])
    assert await homes(db_session) == {"new"}


@pytest.mark.parametrize("fails", ["", "shows"], ids=["the disk is unplugged", "and its library does not answer"])
async def test_a_series_away_for_a_while_finds_its_plays_again(db_session, fails):
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[a_copy()])
    db_session.add_all(seen())
    await db_session.commit()

    # The copy goes on receiving episodes meanwhile.
    grown = held("copy", range(1, 10), name=TRANSLATED, original="Test Series", title=histoire, seconds=of_a_file)
    out = await an_hour(db_session, THEN, times=30, fails=fails, shows=[], uhd=[grown])
    assert {line["reason"] for line in out["skipped_titles"]} == {"only_a_copy"}
    back = held("back", NUMBERS, title=story, seconds=of_a_file)
    await an_hour(db_session, THEN + 30 * HOUR, shows=[back], uhd=[grown])
    assert {(name, series_id) for _, name, series_id in (await history(db_session)).values()} == {("Test Series", "back")}


@pytest.mark.parametrize("left", [{"shows": []}, {}], ids=["the series", "its library"])
async def test_once_the_libraries_forget_the_series_its_copy_takes_over(db_session, left):
    """One of the two was deleted for good."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[a_copy()])
    db_session.add_all(seen())
    await db_session.commit()
    await an_hour(db_session, THEN, times=SETTLED_READINGS - 1, **left, uhd=[a_copy()])
    assert await homes(db_session) == {"old"}
    await an_hour(db_session, THEN + (SETTLED_READINGS - 1) * HOUR, **left, uhd=[a_copy()])
    assert await homes(db_session) == {"copy"}


@pytest.mark.parametrize("together", [0, 1], ids=["the hour after", "both there for an hour"])
@pytest.mark.parametrize("busy", [0, 5], ids=["at once", "once its library is at rest"])
@pytest.mark.parametrize("fails", ["", "shows"], ids=["", "its former library does not answer any more"])
async def test_a_series_moved_to_another_library_is_no_copy(db_session, together, busy, fails):
    """It came when the other left. A reading can take ten minutes more than an hour."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[])
    db_session.add_all(seen())
    await db_session.commit()
    arrived = [held(f"other{hour}", (1,), name=f"Other Series {hour}", seconds=lambda n: 1300.5 + n) for hour in range(1 + busy)]
    at = THEN
    for hour in range(3 + busy):
        await an_hour(
            db_session, at, fails=fails if hour >= together else "", shows=[watched()] if hour < together else [],
            uhd=[a_copy("new"), *arrived[:1 + hour]],
        )
        at += HOUR + timedelta(minutes=10)
    assert await homes(db_session) == {"new"}


async def test_a_copy_that_bears_the_id_played_is_the_one(db_session):
    """It was there before the episodes watched left, but only their ids changed."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[a_copy()])
    db_session.add_all(seen(series_id="copy"))
    await db_session.commit()
    assert (await an_hour(db_session, THEN, shows=[], uhd=[a_copy()]))["paired"] == 8


@pytest.mark.parametrize("left", [range(9, 20), NUMBERS], ids=["others are left", "better files came"])
async def test_what_was_deleted_from_a_series_that_stays_is_not_given_to_a_copy_of_it(db_session, left):
    """The copy came since: nothing but the series played tells that it is one."""
    stays = held("old", left, title=story, seconds=lambda n: of_a_file(n) + 90)
    for episode in stays["episodes"]:
        episode["Id"] = f"since-{episode['Id']}"
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[])
    db_session.add_all(seen(series_id="old"))
    await db_session.commit()
    await an_hour(db_session, THEN, times=3, shows=[stays], uhd=[a_copy(name="Test Series")])
    assert "copy" not in await homes(db_session)


@pytest.mark.parametrize("read_so_far", [range(1, 9), range(1, 4)], ids=["whole", "three episodes"])
async def test_a_series_its_library_still_reads_is_a_doubt(db_session, read_so_far):
    """Left aside for months, the plays are of one the libraries forgot: nothing tells which of the two it is."""
    mine = held("mine", read_so_far, name=TRANSLATED, original="Test Series", title=histoire, seconds=of_a_file)
    await an_hour(db_session, START, times=BEFORE, shows=[], uhd=[a_copy()])
    db_session.add_all(seen())
    await db_session.commit()
    for hour in range(3):
        arrived = held(f"other{hour}", (1,), name=f"Other Series {hour}", seconds=lambda n: 1300.5 + n)
        assert (await an_hour(db_session, THEN + hour * HOUR, shows=[mine, arrived], uhd=[a_copy()]))["paired"] == 0


@pytest.mark.parametrize("never", [False, True], ids=["an episode an hour", "never read whole"])
async def test_some_files_as_long_in_a_library_still_read_are_no_doubt(db_session, never):
    """Any series of the same format can share a few by chance, at the same places: three of the eight here."""
    other = held("other", NUMBERS, name="Other Series", title=lambda n: f"Chapter {n}", seconds=lambda n: of_a_file(n) + (0 if n < 4 else 60))
    lacks = "uhd" if never else ""
    await an_hour(db_session, START, times=BEFORE, lacks=lacks, shows=[watched()], uhd=[other])
    db_session.add_all(seen())
    await db_session.commit()
    for hour in range(3):
        arrived = [] if never else [held(f"late{hour}", (1,), name=f"Late Series {hour}", seconds=lambda n: 1300.5 + n)]
        await an_hour(db_session, THEN + hour * HOUR, lacks=lacks, shows=[a_copy("new")], uhd=[other, *arrived])
    assert await homes(db_session) == {"new"}


async def test_what_a_library_still_read_shows_of_it_as_well_is_no_doubt(db_session):
    """Its folder is in two of them, and one goes on receiving titles."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched()], uhd=[watched()])
    db_session.add_all(seen())
    await db_session.commit()
    for hour in range(2):
        arrived = held(f"late{hour}", (1,), name=f"Late Series {hour}", seconds=lambda n: 1300.5 + n)
        await an_hour(db_session, THEN + hour * HOUR, shows=[a_copy("new")], uhd=[a_copy("new"), arrived])
    assert await homes(db_session) == {"new"}


def _second(series_id: str, name: str) -> dict:
    """Two seasons, the first of two episodes as long as those of the series watched."""
    first = held(f"{series_id}-first", (1, 2), title=lambda n: f"Chapter {n}", seconds=of_a_file)
    then = held(series_id, NUMBERS, name=name, season=2, title=lambda n: f"Chapter {n + 2}", seconds=lambda n: 1900.3 + 3.7 * n)
    return {**then, "episodes": first["episodes"] + then["episodes"]}


async def test_two_episodes_as_long_in_a_series_made_again_as_well_are_no_doubt(db_session):
    """Looked at for its own plays, it is in a library that is still read."""
    await an_hour(db_session, START, times=BEFORE, shows=[watched(), _second("second", "Second Series")], uhd=[])
    db_session.add_all([*seen(), *plays_of("second", NUMBERS, name="Second Series", season=2, seconds=lambda n: 1900.3 + 3.7 * n)])
    await db_session.commit()
    for hour in range(2):
        arrived = held(f"late{hour}", (1,), name=f"Late Series {hour}", seconds=lambda n: 1300.5 + n)
        await an_hour(db_session, THEN + hour * HOUR, shows=[a_copy("new")], uhd=[_second("again", "La Deuxième Série"), arrived])
    assert await homes(db_session) == {"new", "second"}


async def test_two_episodes_as_long_are_no_doubt(db_session):
    """Any series of a library that is still read can hold them by chance."""
    await an_hour(db_session, START, times=BEFORE, shows=[], uhd=[a_copy()])
    db_session.add_all(seen())
    await db_session.commit()
    other = held("other", (1, 2), name="Other Series", title=histoire, seconds=of_a_file)
    assert (await an_hour(db_session, THEN, shows=[other], uhd=[a_copy()]))["paired"] == 8


@pytest.mark.parametrize(("silent_on", "where"), [("", "new"), ("forgotten", "old")], ids=["it says so", "it does not answer"])
async def test_what_the_server_forgot_holds_nothing_back(db_session, silent_on, where):
    """A library that does not answer any more goes on holding a series made again since in another."""
    await an_hour(db_session, START, times=BEFORE, shows=[a_copy("forgotten")], uhd=[])
    db_session.add_all(seen())
    await db_session.commit()
    await an_hour(db_session, THEN, times=2, fails="shows", silent_on=silent_on, shows=[], uhd=[a_copy("new")])
    assert await homes(db_session) == {where}


@pytest.mark.parametrize("away", [0, 1, 30], ids=["made again at once", "an hour after", "a day after"])
async def test_a_film_made_again_is_waited_for(db_session, away):
    """Its new id keeps the day of the former: that day alone would make a copy of it."""
    copy = a_film("copy")
    await an_hour(db_session, START, times=BEFORE, films=[a_film("old", "Test Movie")], films_uhd=[copy])
    db_session.add(film_seen())
    await db_session.commit()

    if away:
        out = await an_hour(db_session, THEN, times=away, films=[], films_uhd=[copy])
        assert out["skipped_titles"] == [{"title": "Test Movie", "reason": "only_a_copy", "kind": "movie", "count": 1}]
    out = await an_hour(db_session, THEN + away * HOUR, films=[a_film("new")], films_uhd=[copy])
    assert (out["paired"], out["skipped_titles"][0]["reason"]) == (0, "movie_not_found")
    await an_hour(db_session, THEN + (away + 1) * HOUR, films=[a_film("new")], films_uhd=[copy])
    assert await homes(db_session) == {"new"}


async def test_a_copy_of_a_film_takes_over_once_the_libraries_forget_it(db_session):
    await an_hour(db_session, START, times=BEFORE, films=[a_film("old", "Test Movie")], films_uhd=[a_film("copy")])
    db_session.add(film_seen())
    await db_session.commit()
    await an_hour(db_session, THEN, times=SETTLED_READINGS - 1, films=[], films_uhd=[a_film("copy")])
    assert await homes(db_session) == {"old"}
    await an_hour(db_session, THEN + (SETTLED_READINGS - 1) * HOUR, films=[], films_uhd=[a_film("copy")])
    assert await homes(db_session) == {"copy"}


@pytest.mark.parametrize("gone", [[], [a_film("old", "Test Movie")]], ids=["forgotten", "remembered"])
async def test_a_film_no_library_shows_is_a_doubt_as_well(db_session, gone):
    """The search gives two of them, and only one is in a library that is read."""
    await an_hour(db_session, START, times=BEFORE, films=gone, films_uhd=[a_film("copy")])
    db_session.add(film_seen())
    await db_session.commit()
    out = await an_hour(db_session, THEN, times=3, films=[], films_uhd=[a_film("copy")], unseen=(a_film("mine"),))
    assert (out["paired"], out["skipped_titles"][0]["reason"]) == (0, "movie_not_found")
