"""Whole seasons and whole series, judged on what the libraries hold: given for good, so never on a guess."""
from datetime import UTC, datetime

import pytest

from services.portal.trophy_rules import RULES
from tests._trophy_inventory_helpers import (
    DAY,
    HOUR,
    LONG_AGO,
    NOW,
    SECOND,
    a_library,
    a_season,
    before,
    held_episode,
    seen,
)
from tests._trophy_inventory_helpers import count_of as _count
from tests._trophy_inventory_helpers import in_a_row as _in_a_row

MINUTE = HOUR / 60


# The season, watched in one go: whether it counts.
@pytest.mark.parametrize(("season", "counts"), [
    (a_season(1, 2, 3), True),
    (a_season(1, 2), False),  # Too short for a season.
    (a_season(2, 3, 4), False),  # The library lacks its beginning,
    (a_season(1, 2, 4), False),  # or an episode in between,
    ([*a_season(1, 4), held_episode(2, last_episode_number=3)], True),  # which one file can hold with another.
    (a_season(1, 2, 3, season=0), False),  # Specials are no season.
    (a_season(1, 2, 3, season=None), False),
    ([*a_season(1, 2, 3), held_episode(4, missed_readings=9)], True),
])
def test_a_season_is_held_from_its_first_episode_on(season, counts):
    assert _count("season_binge", season, _in_a_row(season)) == counts


def test_an_episode_of_the_season_that_nobody_numbered_is_asked_for_too():
    season = [*a_season(1, 2, 3), held_episode(None)]
    assert _count("season_binge", season, _in_a_row(season[:3])) == 0
    assert _count("season_binge", season, _in_a_row(season)) == 1
    # It makes no season of two episodes, and alone says nothing of where the season starts.
    assert _count("season_binge", [*season[:2], season[3]], _in_a_row([*season[:2], season[3]])) == 0
    unnumbered = [held_episode(None, item_id=f"x{n}", name=f"Story {n}") for n in range(3)]
    assert _count("season_binge", unnumbered, _in_a_row(unnumbered)) == 0


def test_a_season_is_watched_whole():
    season = a_season(1, 2, 3, 4)
    assert _count("season_binge", season, _in_a_row(season[:3])) == 0
    # One gone for less than seven days is still asked for: its disk may be off.
    season[3].missed_readings = 9
    assert _count("season_binge", season, _in_a_row(season[:3])) == 0


def test_a_day_runs_from_the_first_start_to_the_last_end():
    season = a_season(1, 2, 3)
    for last_start, counts in ((23.5 * HOUR, 1), (23.5 * HOUR + MINUTE, 0)):
        plays = [seen(title, NOW - 30 * DAY + at) for title, at in zip(season, (0 * HOUR, 5 * HOUR, last_start), strict=True)]
        assert _count("season_binge", season, plays) == counts
        # In any order, and whatever was watched of it before.
        assert _count("season_binge", season, [seen(season[2], NOW - 60 * DAY), *plays]) == counts
        backwards = [play._replace(item_id=title.item_id, item_name=title.name, episode_number=title.episode_number)
                     for play, title in zip(plays, reversed(season), strict=True)]
        assert _count("season_binge", season, backwards) == counts


def test_a_date_at_the_edge_of_the_calendar_breaks_nothing():
    season = a_season(1, 2, 3)
    for moment in (datetime.min.replace(tzinfo=UTC), datetime.max.replace(tzinfo=UTC)):
        assert _count("season_binge", season, [seen(title, moment, lasts=0 * HOUR) for title in season]) == 1


def test_every_season_of_a_series_is_asked_for_and_no_special():
    shelf = [*a_season(1, 2, 3), *a_season(1, 2, season=2), held_episode(1, season=0)]
    assert _count("series_completed", shelf, _in_a_row(shelf[:5])) == 1
    assert _count("series_completed", shelf, _in_a_row(shelf[:4])) == 0
    # Too short to be one.
    assert _count("series_completed", shelf[:2], _in_a_row(shelf[:2])) == 0
    # Nobody numbered it: it is one more to watch.
    assert _count("series_completed", [*shelf, held_episode(None)], _in_a_row(shelf)) == 0


def test_every_copy_of_a_series_is_one_series():
    copies = [*a_season(1, 2, 3), *a_season(1, 2, 3, library_id="4k", series_id="copy")]
    assert _count("series_completed", copies, _in_a_row(copies[:3])) == 1
    # Two episodes, twice, are too short for a series.
    assert _count("series_completed", [*copies[:2], *copies[3:5]], _in_a_row([*copies[:2], *copies[3:5]])) == 0
    # The other library holds one more.
    assert _count("series_completed", [*copies, held_episode(4, library_id="4k", series_id="copy")], _in_a_row(copies[:3])) == 0


@pytest.mark.parametrize("key", ["season_binge", "series_completed"])
def test_a_series_still_moving_does_not_count_yet(key):
    season = a_season(1, 2, 3)
    plays = _in_a_row(season)
    for day in ("released_at", "arrived_at"):
        for since, counts in ((-3 * DAY, 0), (13.9 * DAY, 0), (14 * DAY, 1)):  # The first is still to come.
            setattr(season[1], day, NOW - since)
            assert _count(key, season, plays) == counts, day
    # An episode of that season is announced, or of another it does not hold.
    for title in season:
        title.tmdb_id = 7
    assert _count(key, season, plays, awaited={(7, 1)}) == 0
    assert _count(key, season, plays, awaited={(7, 2), (8, 1)}) == 1


def test_an_episode_to_come_holds_back_the_copy_without_a_number():
    """Its second season is only there: the number that is announced is that of the first."""
    numbered = a_season(1, 2, 3, tmdb_id=7)
    copy = [held_episode(n, season, item_id=f"4k-{season}-{n}", series_id="4k", library_id="4k") for season in (1, 2) for n in (1, 2, 3)]
    plays = [*_in_a_row(numbered), *(seen(title, NOW - 60 * DAY + n * HOUR) for n, title in enumerate(copy[3:]))]
    assert _count("season_binge", [*numbered, *copy], plays) == 2
    assert _count("season_binge", [*numbered, *copy], plays, awaited={(7, 2)}) == 1
    assert _count("series_completed", [*numbered, *copy], plays, awaited={(7, 2)}) == 0


@pytest.mark.parametrize("key", ["season_binge", "series_completed"])
@pytest.mark.parametrize(("libraries", "tells"), [
    ([a_library(complete_readings=167)], False),
    ([a_library(), a_library("new", None, complete_readings=0, listed_at=None)], False),
    ([a_library(), a_library("films", "movies", complete_readings=0, listed_at=None)], True),
    ([a_library(listed_at=NOW - 23 * HOUR)], True),
    ([a_library(listed_at=NOW - 25 * HOUR)], False),
    # Refused since one reading under a clock ahead of the time.
    ([a_library(listed_at=NOW + 60 * DAY)], False),
    ([a_library(), a_library("other", listed_at=NOW - 9 * DAY)], True),  # It holds none of hers.
])
def test_a_library_not_well_known_makes_both_rules_silent(key, libraries, tells):
    """Not nought: the progress shown would fall for everybody."""
    season = a_season(1, 2, 3)
    assert _count(key, season, _in_a_row(season), *libraries) == (1 if tells else None)


@pytest.mark.parametrize("key", ["season_binge", "series_completed"])
@pytest.mark.parametrize("unknown", [{"has_aged": False}, {"awaited": None}], ids=str)
def test_both_rules_are_silent_while_what_came_or_is_to_come_is_unknown(key, unknown):
    season = a_season(1, 2, 3)
    assert _count(key, season, _in_a_row(season), **unknown) is None


@pytest.mark.parametrize("key", ["season_binge", "series_completed"])
def test_an_episode_watched_before_the_library_is_read_again_says_that_others_may_have_come(key):
    season = a_season(1, 2, 3)
    came_since = held_episode(4)
    # The library was read an hour ago. One that is gone for long holds nothing back.
    for watched, counts in ((NOW - 40 * MINUTE, 0), (NOW - 1.5 * HOUR, 0), (NOW - 3 * HOUR, 1)):
        assert _count(key, season, [*_in_a_row(season), seen(came_since, watched)]) == counts
    special = held_episode(4, season=0)
    assert _count(key, season, [*_in_a_row(season), seen(special, NOW - 40 * MINUTE)]) == 1


# What became of a series watched whole: the titles that stand for it today, and whether they were seen.
SEASON = a_season(1, 2, 3, tmdb_id=7)
UNTITLED = [held_episode(n, name=f"Episode {n}") for n in (1, 2, 3)]


def _now(titles, **fields):
    return [held_episode(title.episode_number, **{
        **{key: getattr(title, key) for key in ("name", "runtime_ticks", "tmdb_id", "series_id", "item_id")}, **fields,
    }) for title in titles]


@pytest.mark.parametrize(("before_, now, seen_whole"), [
    pytest.param(SEASON, SEASON, True, id="nothing"),
    pytest.param(SEASON, _now(SEASON, item_id="better copy", runtime_ticks=9 * SECOND), True, id="files replaced"),
    pytest.param(SEASON, _now(SEASON, item_id="new", series_id="new", tmdb_id=None), True, id="made again"),
    pytest.param(UNTITLED, _now(UNTITLED, item_id="new", series_id="new"), True, id="made again, no titles, same lengths"),
    pytest.param(UNTITLED, _now(UNTITLED, item_id="new", series_id="new", runtime_ticks=9 * SECOND), False,
                 id="made again, no titles, other lengths"),
    pytest.param(SEASON, _now(SEASON, series_key="anothername"), True, id="series renamed"),
    pytest.param(SEASON, [held_episode(n, series="Another", item_id=SEASON[n - 1].item_id) for n in (1, 2, 3)], True,
                 id="series renamed, same places and lengths"),
    pytest.param(SEASON, [held_episode(n, series="Another", name=f"Other {n}", item_id=SEASON[n - 1].item_id, runtime_ticks=n * SECOND)
                          for n in (1, 2, 3)], False, id="ids given to another series"),
    pytest.param(SEASON, [held_episode(n, name=f"Other {n}", series_id="other", item_id=f"other-{n}", runtime_ticks=n * SECOND)
                          for n in (1, 2, 3)], False, id="another series of that name"),
    pytest.param(SEASON, [held_episode(n, name=f"Other {n}", item_id=f"other-{n}", runtime_ticks=n * SECOND)
                          for n in (1, 2, 3)], False, id="another series of that name, under the id it had"),
    pytest.param(SEASON, _now(SEASON, name="Titled in French", item_id="new"), True, id="files replaced and titled again"),
    pytest.param(SEASON, [*_now(SEASON[:2]), held_episode(3, name="Another", item_id="new", tmdb_id=7)], True,
                 id="a file replaced and titled again"),
])
def test_what_was_watched_is_told_by_two_clues(before_, now, seen_whole):
    assert _count("series_completed", now, _in_a_row(before_)) == seen_whole


def test_a_series_without_a_number_is_not_the_one_of_its_name():
    """« Ghosts » is British, and American: nothing but its episodes says which one it is."""
    british = a_season(1, 2, 3, series="Ghosts", tmdb_id=88)

    def american(**fields):
        return [held_episode(n, series="Ghosts", series_id="us", item_id=f"us-{n}", **{
            "name": f"American story {n}", "runtime_ticks": n * SECOND, **fields,
        }) for n in (1, 2, 3, 4)]

    plays = _in_a_row(british)
    assert _count("series_completed", [*british, *american()], plays) == 1
    # A copy of the British one, that holds one more.
    copy = american(name="Story 1 1")
    for title in copy:
        title.name = f"Story 1 {title.episode_number}"
    assert _count("series_completed", [*british, *copy], plays) == 0
    # Nothing tells.
    assert _count("series_completed", [*british, *american(name="Episode", runtime_ticks=None)], plays) == 0


def test_two_series_of_one_name_and_no_number_are_told_apart():
    """The media server may know the number of neither."""
    british = a_season(1, 2, 3, series="Ghosts")
    american = [held_episode(n, series="Ghosts", series_id="us", item_id=f"us-{n}", name=f"American story {n}", runtime_ticks=n * SECOND)
                for n in (1, 2, 3)]
    copy = [held_episode(n, series="Ghosts", series_id="4k", item_id=f"4k-{n}", library_id="4k") for n in (1, 2, 3)]
    shelf = [*british, *american, *copy]
    assert _count("series_completed", shelf, _in_a_row(british)) == 1
    assert _count("series_completed", shelf, _in_a_row(american)) == 1
    assert _count("series_completed", shelf, _in_a_row([*british, *american])) == 2
    # One season here, the next one there: nothing says that they are two.
    second = [held_episode(n, 2, series="Ghosts", series_id="4k", item_id=f"4k-2-{n}", library_id="4k") for n in (1, 2, 3)]
    assert _count("series_completed", [*british, *second], _in_a_row(british)) == 0
    assert _count("series_completed", [*british, *second], _in_a_row([*british, *second])) == 1


@pytest.mark.parametrize(("index", "series"), [
    ({"x": (1, "x"), "y": (1, "x")}, 1),  # Not read again yet, or never: « Y » was taken for « X ».
    ({"x": (1, "x")}, 1),
    ({"x": (1, "x"), "y": (1, "y")}, 0),  # Renamed: one series, of which « Y » is another copy.
])
def test_a_number_under_two_names_is_believed_when_the_index_gives_it_to_both(index, series):
    x = a_season(1, 2, 3, series="X", tmdb_id=1)
    y = [held_episode(n, series="Y", tmdb_id=1, name=f"Other {n}", library_id="4k") for n in (1, 2, 3, 4)]
    assert _count("series_completed", [*x, *y], _in_a_row(x), index=index) == series


def test_a_series_renamed_as_the_server_is_installed_again_is_still_that_one():
    """The index forgets the ids of before at once, the shelves a week later."""
    gone = a_season(1, 2, 3, series="Test Series", tmdb_id=1, missed_readings=9)
    now = [held_episode(n, series="Renamed", tmdb_id=1, item_id=f"new-{n}") for n in (1, 2, 3)]
    assert _count("series_completed", [*gone, *now], _in_a_row(gone), index={"renamed": (1, "renamed")}) == 1


def test_no_date_is_ever_given():
    """Nothing says what the libraries held on a day gone by."""
    season = a_season(1, 2, 3)
    for key in ("season_binge", "series_completed"):
        assert list(RULES[key].read(before(season, _in_a_row(season))).steps) == [None]
    assert season[0].arrived_at == LONG_AGO


@pytest.mark.parametrize(("last", "seasons"), [(None, 0), (3, 1), (2011, 0)])
def test_a_year_read_as_a_last_episode_fills_no_gap(last, seasons):
    """The third episode is missing, unless the file of the second one holds both."""
    titles = [held_episode(number, last_episode_number=last if number == 2 else None) for number in (1, 2, 4, 5)]

    assert _count("season_binge", titles, _in_a_row(titles)) == seasons
