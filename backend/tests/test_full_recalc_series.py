"""Whole seasons and whole series, judged as on the day they were won: what came since was not asked for, and
what left since took its proof along."""
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from constants.full_recalc import KeptBecause, TakenBecause
from services.portal.full_recalc._careful import Careful, Doubts
from services.portal.full_recalc._judge import NotTold
from services.portal.trophy_rules import Title
from tests._trophy_inventory_helpers import (
    a_library,
    a_season,
    held_episode,
    in_a_row,
    seen,
)
from tests._trophy_rule_helpers import player_of
from tests.test_full_recalc_table import (
    DAY,
    HOUR,
    NOW,
    UPDATED,
    holder,
    outcome_of,
)

READ_FIRST = UPDATED - 20 * DAY
BOTH = pytest.mark.parametrize("trophy_id", ["completionist_1", "season_binge_1"])


def shelves(name: str = "Series 1", *numbers: int, season: int = 1, **fields) -> list:
    return a_season(*(numbers or (1, 2, 3)), season=season, series=name, **{"arrived_at": READ_FIRST, **fields})


def told(trophy_id: str, titles: list, plays: list, *, won_at: datetime = NOW - 28 * DAY, **inventory):
    """What becomes of it, ``None`` when it is proved."""
    about = replace(player_of([]).inventory, **{"titles": titles, "libraries": [a_library()], "has_aged": True, **inventory})
    series = {(title.series_id, title.series_key) for title in titles} | {(play.series_id, play.series_name) for play in plays}
    names = sorted({name for _, name in series})
    known = {series_id: Title(2020, "fr", None, None, False, name=name, is_series=True, tmdb_id=1 + names.index(name)) for series_id, name in series}
    held = holder(plays, trophy_id, won_at=won_at, inventory=about, titles=known)
    return outcome_of(trophy_id, held, besides=Doubts(first_reading=READ_FIRST))


def why(trophy_id: str, titles: list, plays: list, **fields) -> object:
    outcome = told(trophy_id, titles, plays, **fields)
    return outcome and outcome.reason


def test_a_season_added_since_takes_nothing_back():
    ones = [title for n in range(5) for title in shelves(f"Series {n}")]
    twos = [title for n in range(2) for title in shelves(f"Series {n}", season=2)]
    plays = in_a_row(ones)
    assert why("completionist_2", ones, plays) is None
    assert why("completionist_2", [*ones, *twos], plays) is KeptBecause.MAY_HAVE_COUNTED


@BOTH
@pytest.mark.parametrize("arrived_at", [NOW - 16 * DAY, READ_FIRST], ids=["since", "before the first reading"])
def test_an_episode_out_since_takes_nothing_back(trophy_id, arrived_at):
    shelf = shelves()
    more = held_episode(4, series="Series 1", released_at=NOW - 26 * DAY, arrived_at=arrived_at)
    assert why(trophy_id, [*shelf, more], in_a_row(shelf)) is KeptBecause.MAY_HAVE_COUNTED


def test_two_tiers_won_on_two_days_are_judged_on_each():
    shelf = shelves()
    more = held_episode(4, series="Series 1", released_at=NOW - 26 * DAY, arrived_at=READ_FIRST)
    player = replace(player_of(in_a_row(shelf), now=NOW), inventory=replace(
        player_of([]).inventory, titles=[*shelf, more], libraries=[a_library()], has_aged=True,
    ))
    player = replace(player, titles={more.series_id: Title(2020, "fr", None, None, False, name=more.series_key, is_series=True, tmdb_id=1)})
    careful = Careful(player, Doubts(first_reading=READ_FIRST))
    assert [careful.may_give("series_completed", 1, NOW - days * DAY) for days in (27, 25, 27)] == [True, False, True]


@BOTH
def test_what_was_begun_only_goes(trophy_id):
    """Three seasons begun were enough, before."""
    shelf = [title for season in (1, 2, 3) for title in shelves(season=season)]
    assert why(trophy_id, shelf, [play for play in in_a_row(shelf) if play.episode_number == 1]) is TakenBecause.WHOLE_ON_THE_DAY


def test_a_season_begun_before_the_libraries_were_listed_was_asked_for():
    """The first one whole, one episode of the second: it was there, then, and never finished."""
    shelf = [*shelves(), *shelves(season=2)]
    assert why("completionist_1", shelf, in_a_row(shelf[:4])) is TakenBecause.WHOLE_ON_THE_DAY


@pytest.mark.parametrize(("begun", "reason"), [
    (NOW - 5 * DAY, KeptBecause.MAY_HAVE_COUNTED), (NOW - 28 * DAY - HOUR / 4, KeptBecause.MAY_HAVE_COUNTED),
    (NOW - 28 * DAY - HOUR / 2, TakenBecause.WHOLE_ON_THE_DAY), (NOW - 40 * DAY, TakenBecause.WHOLE_ON_THE_DAY),
], ids=["since", "over since", "just before", "before"])
def test_a_season_begun_since_may_have_come_since(begun, reason):
    """An old series, brought season after season: the first reading dates them all of one day."""
    first, second = shelves(), shelves(season=2)
    assert why("completionist_1", [*first, *second], [*in_a_row(first), seen(second[0], begun)]) is reason


def test_what_was_whole_on_the_day_is_what_the_screen_tells_of():
    """One of them has a season more since: of the five it asks for, two were whole, and one is."""
    shelf = [*shelves("Series 1"), *shelves("Series 2")]
    later = shelves("Series 2", season=2, released_at=NOW - 26 * DAY)
    gone = told("completionist_2", [*shelf, *later], in_a_row(shelf))
    assert (gone.found, gone.asked, gone.progress) == (2, 5, 1)


def test_a_season_that_was_there_already_was_asked_for():
    """Listed long before the trophy was won, and not begun: nothing says that it came since."""
    shelf = [*shelves(arrived_at=NOW - 90 * DAY), *shelves(season=2, arrived_at=NOW - 90 * DAY)]
    assert why("completionist_1", shelf, in_a_row(shelf[:3])) is TakenBecause.WHOLE_ON_THE_DAY


@BOTH
def test_a_series_no_library_holds_took_its_proof_with_it(trophy_id):
    gone = in_a_row(shelves("Series 9"))
    assert why(trophy_id, [], gone) is KeptBecause.MAY_HAVE_COUNTED
    assert why(trophy_id, [], gone[:2]) is TakenBecause.WHOLE_ON_THE_DAY


EIGHT = shelves("Series 1", *range(1, 9))


@BOTH
@pytest.mark.parametrize("left", [
    shelves(season=2), EIGHT[1:], EIGHT[:4] + EIGHT[5:], EIGHT[7:], [*EIGHT[1:], *shelves(season=2)],
    # Made again ten days ago, from other files: too late to be judged whole, and nothing tells that it is the same.
    [held_episode(title.episode_number, series="Series 1", series_id="again", item_id=f"again-{title.item_id}", arrived_at=NOW - 10 * DAY,
                  runtime_ticks=title.runtime_ticks * 2) for title in EIGHT],
], ids=["the next season is left", "the first one went", "one of the middle went", "one is left", "one went, a season is left", "made again"])
def test_an_episode_watched_and_erased_since_takes_nothing_back(trophy_id, left):
    """What was watched is what an admin makes room with."""
    assert why(trophy_id, EIGHT, in_a_row(EIGHT)) is None
    assert not isinstance(why(trophy_id, left, in_a_row(EIGHT)), TakenBecause)


@BOTH
@pytest.mark.parametrize(("watched", "gone", "reason"), [
    (3, 1, TakenBecause.WHOLE_ON_THE_DAY), (6, 1, TakenBecause.WHOLE_ON_THE_DAY),
    # As many as are left: the one that went may be the one nobody proves. And with none left, nothing was begun for certain.
    (7, 1, KeptBecause.MAY_HAVE_COUNTED), (3, 3, KeptBecause.MAY_HAVE_COUNTED),
])
def test_a_series_that_held_more_than_was_watched_was_not_whole(trophy_id, watched, gone, reason):
    """What an admin makes room with is what was watched: that says nothing of the rest."""
    assert why(trophy_id, EIGHT[gone:], in_a_row(EIGHT[:watched])) is reason


@BOTH
def test_two_series_of_one_name_are_not_counted_together(trophy_id):
    """The other one is long, and was not watched. TMDB tells them apart."""
    short = shelves("Series 1", tmdb_id=1)
    long = shelves("Series 1", *range(1, 21), tmdb_id=2, series_id="another", released_at=NOW - 900 * DAY)
    for title in long:
        title.item_id, title.name, title.runtime_ticks = f"another-{title.episode_number}", f"Tale {title.episode_number}", 9 * title.runtime_ticks
    assert why(trophy_id, [*short[1:], *long], in_a_row(short)) is KeptBecause.MAY_HAVE_COUNTED


def test_a_series_that_lost_an_episode_counts_once():
    """Whole by what is left, and in doubt by what is not."""
    one = replace(player_of(in_a_row(EIGHT), now=NOW), inventory=replace(
        player_of([]).inventory, titles=EIGHT[1:], libraries=[a_library()], has_aged=True,
    ))
    careful = Careful(one, Doubts(first_reading=READ_FIRST))
    assert [careful.may_give("series_completed", count, NOW - 28 * DAY) for count in (1, 2)] == [True, False]


@BOTH
def test_a_special_is_no_trace_of_an_episode_that_left(trophy_id):
    """No shelf ever tells of one: it would keep the trophy of anybody who began the series."""
    specials = shelves("Series 1", *range(1, 4), season=0)
    begun = [title for season in (1, 2, 3) for title in shelves(season=season) if title.episode_number == 1]
    shelf = [title for season in (0, 1, 2, 3) for title in shelves(season=season)]
    assert why(trophy_id, shelf, in_a_row([*begun, specials[0]])) is TakenBecause.WHOLE_ON_THE_DAY
    assert why(trophy_id, [], in_a_row(specials)) is TakenBecause.WHOLE_ON_THE_DAY


@pytest.mark.parametrize(("gap", "reason"), [
    (365 * DAY, TakenBecause.WHOLE_ON_THE_DAY), (13 * HOUR, TakenBecause.WHOLE_ON_THE_DAY), (11 * HOUR, KeptBecause.MAY_HAVE_COUNTED),
])
def test_three_episodes_make_a_season_within_a_day_alone(gap, reason):
    """Of a series no library holds any more: nothing tells how many there were, but the days are known."""
    plays = [seen(title, datetime(2024, 1, 5, tzinfo=UTC) + n * gap) for n, title in enumerate(shelves("Series 9"))]
    assert why("season_binge_1", [], plays) is reason
    assert why("completionist_1", [], plays) is KeptBecause.MAY_HAVE_COUNTED


def test_episodes_of_two_seasons_make_none():
    """Two of the first and one of the second, in one evening."""
    evening = in_a_row([*shelves("Series 9")[:2], *shelves("Series 9", season=2)[:1]])
    assert why("season_binge_1", [], evening) is TakenBecause.WHOLE_ON_THE_DAY
    assert why("completionist_1", [], evening) is KeptBecause.MAY_HAVE_COUNTED


def test_nothing_is_said_while_the_libraries_are_not_known():
    with pytest.raises(NotTold):
        why("completionist_1", [], [], has_aged=False)
