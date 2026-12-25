"""A series finished counts for good, once, whatever the libraries do of it: removed, renamed, identified anew."""
import pytest

from services.portal.trophy_rules import FINISHED, RULES, Kept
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


def _kept(key, titles, plays) -> list[Kept]:
    """What was found the day the libraries held these."""
    return [Kept(one.series_key, one.season_number, one.plays) for one in FINISHED[key](before(titles, plays))]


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
    titles, other = a_season(1, 2, 3), [held_episode(n, series="Another Test Series", name=f"Tale {n}") for n in (1, 2, 3)]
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
@pytest.mark.parametrize(("name", "length", "count"), [
    ("Story 1", 0, 1),
    # No list knows how every language says « Episode 1 », and it is that of every series: another length tells.
    ("Серия", 1, 2),
    ("Episode", 0, 2),
], ids=["the same files", "one name in every series", "nobody's title"])
def test_a_series_renamed_and_made_again_is_known_by_its_files(key, name, length, count):
    """Without a number, and watched again whole: other plays, of files whose title and length are the same."""
    def shelf(series: str, off: int) -> list:
        return [
            held_episode(n, series=series, item_id=f"{series}-{n}", name=f"{name} {n}", runtime_ticks=1000 + n + off) for n in (1, 2, 3)
        ]
    first, second = shelf("Test Series", 0), shelf("Renamed Since", length)
    plays = in_a_row(first) + in_a_row(second)
    kept = _kept(key, first, plays)
    assert len(kept) == 1
    assert count_of(key, second, plays, kept=kept) == count
    assert count_of(key, [], plays, kept=[*kept, *_kept(key, second, plays)]) == count


def test_a_series_renamed_before_it_had_a_number_is_known_by_its_last_name():
    """Its plays bear the first one; made again since, its files are others."""
    renamed = [held_episode(n, series_key="renamed") for n in (1, 2, 3)]
    first = [play._replace(series_name="Test Series") for play in in_a_row(renamed)]
    kept = _kept(SERIES, renamed, first)
    assert [one.series_key for one in kept] == ["renamed"]
    again = [held_episode(n, series="Renamed", item_id=f"again-{n}", series_id="again", tmdb_id=7, name="Tale", runtime_ticks=n) for n in (1, 2, 3)]
    assert count_of(SERIES, again, first + in_a_row(again), kept=kept) == 1


def test_one_episode_in_common_does_not_make_two_series_one():
    """Half of them do."""
    first = a_season(1, 2, 3)
    second = [held_episode(n, series="Another Test Series", name=f"Tale {n}") for n in (1, 2)] + [
        held_episode(3, series="Another Test Series"),
    ]
    plays = in_a_row(first) + in_a_row(second)
    kept = _kept(SERIES, first, plays)
    assert count_of(SERIES, second, plays, kept=kept) == 2
    second[1:2] = [held_episode(2, series="Another Test Series")]
    plays = in_a_row(first) + in_a_row(second)
    assert count_of(SERIES, second, plays, kept=_kept(SERIES, first, plays)) == 1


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
