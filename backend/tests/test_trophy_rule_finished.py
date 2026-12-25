"""A series finished counts for good, once, whatever the libraries do of it: removed, renamed, identified anew."""
import pytest

from services.portal.trophy_rules import FINISHED, RULES, Finished
from tests._trophy_inventory_helpers import (
    DAY,
    HOUR,
    NOW,
    a_library,
    a_season,
    before,
    count_of,
    held_episode,
    in_a_row,
    seen,
)

SERIES, SEASONS = "series_completed", "season_binge"
BOTH = pytest.mark.parametrize("key", [SERIES, SEASONS])


def _kept(key, titles, plays) -> list[Finished]:
    """What was found the day the libraries held these."""
    return list(FINISHED[key](before(titles, plays)))


def _copy(titles, **fields) -> list:
    """The same episodes, but for ``fields``: moved, renamed, identified anew."""
    return [
        held_episode(title.episode_number, title.season_number, **{
            "name": title.name, "runtime_ticks": title.runtime_ticks, "series_id": title.series_id,
            "series_key": title.series_key, "tmdb_id": title.tmdb_id, "item_id": title.item_id, **fields,
        })
        for title in titles
    ]


@BOTH
def test_a_series_removed_once_finished_still_counts(key):
    titles, other = a_season(1, 2, 3), a_season(1, 2, 3, series="Another Test Series")
    plays = in_a_row(titles) + in_a_row(other)
    kept = _kept(key, titles + other, plays)
    assert len(kept) == 2
    assert count_of(key, titles + other, plays, kept=kept) == 2  # Nothing counts twice.
    assert count_of(key, titles, plays, kept=kept) == 2
    assert count_of(key, [], plays, kept=kept) == 2
    assert count_of(key, [], plays) == 0


@BOTH
def test_nothing_is_said_of_it_while_a_library_is_not_known(key):
    titles = a_season(1, 2, 3)
    plays = in_a_row(titles)
    assert count_of(key, [], plays, a_library(complete_readings=3), kept=_kept(key, titles, plays)) is None


def test_a_series_that_gains_a_season_still_counts():
    titles = a_season(1, 2, 3)
    plays = in_a_row(titles)
    kept = _kept(SERIES, titles, plays)
    grown = titles + a_season(1, 2, 3, season=2)
    assert count_of(SERIES, grown, plays) == 0
    assert count_of(SERIES, grown, plays, kept=kept) == 1


@BOTH
@pytest.mark.parametrize("changed", [
    {"series_key": "renamed", "tmdb_id": 7},
    {"tmdb_id": 8},
    {"tmdb_id": None},
    {"tmdb_id": 8, "series_key": "takenforanother"},
], ids=["renamed", "identified anew", "number lost", "taken for another until then"])
def test_a_series_that_changes_name_or_number_counts_once(key, changed):
    """The same files, so the same plays prove it."""
    titles = a_season(1, 2, 3, tmdb_id=7)
    plays = in_a_row(titles)
    kept = _kept(key, titles, plays)
    now = _copy(titles, **changed)
    assert count_of(key, now, plays, kept=kept) == 1
    # Both kept: the one found under each name.
    assert count_of(key, [], plays, kept=[*kept, *_kept(key, now, plays)]) == 1


@BOTH
@pytest.mark.parametrize(("before_that", "since"), [
    ({"tmdb_id": 7}, {"tmdb_id": 7, "series_key": "renamed"}),
    ({"tmdb_id": 7}, {}),
    ({}, {"tmdb_id": 7}),
    ({}, {}),
], ids=["same number", "number lost", "number found", "never a number"])
def test_a_series_made_again_and_watched_again_counts_once(key, before_that, since):
    """Other files, other plays: only its number or its name says it is the same."""
    titles = a_season(1, 2, 3, **before_that)
    again = _copy(titles, **{"tmdb_id": None, **since, "series_id": "again", "runtime_ticks": 5, "name": "Episode"})
    for title in again:
        title.item_id = f"again-{title.episode_number}"
    first, second = in_a_row(titles), [play._replace(session_key=f"again-{play.item_id}") for play in in_a_row(again)]
    kept = _kept(key, titles, first)
    assert len(kept) == len(_kept(key, again, second)) == 1
    assert count_of(key, again, first + second, kept=kept) == 1


@BOTH
def test_two_series_of_one_name_count_for_two(key):
    """Each with a number of its own, one after the other."""
    one, other = a_season(1, 2, 3, tmdb_id=7), a_season(1, 2, 3, tmdb_id=8, series_id="other")
    for title in other:
        title.item_id, title.name, title.runtime_ticks = f"other-{title.episode_number}", f"Tale {title.episode_number}", 5
    first, second = in_a_row(one), in_a_row(other)
    kept = [*_kept(key, one, first), *_kept(key, other, second)]
    assert count_of(key, one + other, first + second) == 2
    assert count_of(key, other, first + second, kept=kept) == 2
    assert count_of(key, [], first + second, kept=kept) == 2
    # Without one, nothing tells the first from the second any more, but for what it was found to be since.
    unnumbered = kept[0]._replace(series_key="testseries")
    assert count_of(key, [], first + second, kept=[unnumbered, kept[1]]) == 1
    assert count_of(key, [], first + second, kept=[unnumbered, *kept]) == 2


@BOTH
def test_a_play_that_counts_no_more_takes_its_series_away(key):
    """Erased, left out of the statistics, or of an account linked to somebody else since."""
    titles = a_season(1, 2, 3)
    plays = in_a_row(titles)
    kept = _kept(key, titles, plays)
    assert count_of(key, [], plays[1:], kept=kept) == 0
    assert count_of(key, [], [*plays, seen(titles[0], NOW - DAY, session_key="again")], kept=kept) == 1


def test_a_season_is_kept_by_the_plays_of_its_day():
    """The episode watched long before is not one of them."""
    titles = a_season(1, 2, 3)
    early = seen(titles[0], NOW - 400 * DAY, session_key="early")
    kept, = _kept(SEASONS, titles, [early, *in_a_row(titles)])
    assert early.session_key not in kept.plays
    assert (kept.season_number, len(kept.plays)) == (1, 3)
    whole, = _kept(SERIES, titles, [early, *in_a_row(titles)])
    assert early.session_key in whole.plays
    assert whole.season_number == 0


def test_a_season_and_its_series_are_two_things():
    """A season in a day is not a series watched whole, and the other way round."""
    titles = a_season(1, 2, 3) + a_season(1, 2, 3, season=2)
    plays = in_a_row(titles[:3]) + in_a_row(titles[3:], gap=2 * DAY)
    kept = _kept(SEASONS, titles, plays) + _kept(SERIES, titles, plays)
    assert [finished.season_number for finished in kept] == [1, 0]
    assert count_of(SEASONS, [], plays, kept=kept) == 1
    assert count_of(SERIES, [], plays, kept=kept) == 1
    assert count_of(SERIES, [], plays, kept=kept[:1]) == 0


def test_a_season_watched_out_of_order_across_midnight_is_found_with_its_plays():
    titles = a_season(1, 2, 3, 4)
    plays = in_a_row([titles[2], titles[0], titles[3], titles[1]], gap=7 * HOUR)
    kept, = _kept(SEASONS, titles, plays)
    assert kept.plays == {play.session_key for play in plays}
    assert RULES[SEASONS].read(before(titles, in_a_row(titles, gap=8 * HOUR))).value == 0
