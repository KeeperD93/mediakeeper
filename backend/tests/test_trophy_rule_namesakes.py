"""Two series of one name: whoever has seen the first is not given the second, whatever the media server knows of them."""
import pytest

from tests._trophy_inventory_helpers import (
    SECOND,
    a_season,
    count_of,
    held_episode,
    in_a_row,
)

WHOLE_SERIES, WHOLE_SEASONS = "series_completed", "season_binge"


def _ghosts(series_id: str, *numbers: int, season: int = 1, story: str | None = None, lasts: int = 0, **fields):
    """Episodes of a « Ghosts », British or American. Without a story, their titles are « Episode 1 » and so on."""
    return [held_episode(n, season, series="Ghosts", **{
        "series_id": series_id, "item_id": f"{series_id}-{season}-{n}", "name": f"{story} {season} {n}" if story else f"Episode {n}",
        "runtime_ticks": (1300 + 100 * lasts + 7 * n) * SECOND, **fields,
    }) for n in numbers]


BRITISH = _ghosts("uk", 1, 2, 3, story="Story", tmdb_id=88)
AMERICAN = _ghosts("us", 1, 2, 3, story="American story", lasts=9, tmdb_id=99)


@pytest.mark.parametrize(("third", "counts"), [
    # A season in another folder, that nobody identified: of which one?
    (_ghosts("other", 1, 2, 3, season=2, story="Story"), 0),
    (_ghosts("other", 1, 2, 3, lasts=5), 0),
    # Its episodes say that it is a copy of the British one, which holds one more here and not there.
    (_ghosts("4k", 1, 2, 3, story="Story", lasts=5), 1),
    (_ghosts("4k", 1, 2, 3, 4, story="Story"), 0),
    # A copy of the American one, or neither.
    (_ghosts("4k", 1, 2, 3, 4, story="American story", lasts=5), 1),
    (_ghosts("other", 1, 2, 3, 4, story="Another", lasts=5), 1),
    # The titles of one, the lengths of the other.
    (_ghosts("4k", 1, 2, 3, story="American story"), 0),
    # The media server lost the number of some of its episodes.
    (_ghosts("uk", 4, story="Story"), 0),
    (_ghosts("us", 4, story="American story", lasts=9), 1),
])
def test_next_to_two_that_have_a_number_one_that_has_none(third, counts):
    """All that is watched is the three episodes of the British one."""
    shelf = [*BRITISH, *AMERICAN, *third]
    assert count_of(WHOLE_SERIES, [*BRITISH, *AMERICAN], in_a_row(BRITISH)) == 1
    assert count_of(WHOLE_SERIES, shelf, in_a_row(BRITISH)) == counts


def test_two_without_a_number_do_not_complete_each_other():
    """One of them titles its episodes, the other does not: nothing tells whether they are one."""
    british, american = _ghosts("uk", 1, 2, 3, 4, story="Story"), _ghosts("us", 1, 2, 3, 4, lasts=9)
    shelf = [*british, *american]
    for watched, counts in (
        ([*british[:3], *american[:2], american[3]], 0),  # One episode short of each.
        (british, 0), (american, 0), (shelf, 1),
    ):
        assert count_of(WHOLE_SERIES, shelf, in_a_row(watched)) == counts
        assert count_of(WHOLE_SEASONS, shelf, in_a_row(watched)) == counts
    # Copies that last the same, or bear the same titles, are one episode at each place.
    for copy in (_ghosts("4k", 1, 2, 3, 4), _ghosts("4k", 1, 2, 3, 4, story="Story", lasts=5)):
        assert count_of(WHOLE_SERIES, [*british, *copy], in_a_row(british)) == 1


def test_two_too_short_to_be_series_do_not_make_one():
    shelf = [*_ghosts("uk", 1, 2, story="Story"), *_ghosts("us", 1, 2, lasts=9)]
    assert count_of(WHOLE_SERIES, shelf, in_a_row(shelf)) == 0


@pytest.mark.parametrize("numbers", [(88, 99), (None, None)], ids=["both numbered", "neither"])
def test_a_server_installed_again_that_gives_the_id_of_one_to_the_other(numbers):
    """Their episodes are called « Episode 1 » and so on: only their lengths tell them apart."""
    before_ = _ghosts("uk", 1, 2, 3, tmdb_id=numbers[0])
    british = _ghosts("new", 1, 2, 3, tmdb_id=numbers[0])
    american = _ghosts("uk", 1, 2, 3, lasts=9, item_id="new", tmdb_id=numbers[1])
    assert count_of(WHOLE_SERIES, [*british, *american], in_a_row(before_)) == (1 if numbers[0] else 0)
    # Its file was replaced: with no better candidate, its id and its place say enough.
    assert count_of(WHOLE_SERIES, american, in_a_row(before_)) == 1


TITLED = a_season(1, 2, 3)
UNTITLED = [held_episode(n, name=f"Episode {n}") for n in (1, 2, 3)]


@pytest.mark.parametrize(("played", "shelf", "counts"), [
    (TITLED, TITLED, 1),
    (TITLED, [*TITLED, held_episode(1, 2, name="Story 1 1")], 0),  # Borne twice, a title says neither.
    (UNTITLED, UNTITLED, 0),
    (TITLED, a_season(1, 2, 3, series="Another", series_id="testseries"), 0),
])
def test_an_import_that_kept_no_number_is_told_by_its_titles(played, shelf, counts):
    """All that the other tool wrote down of an episode: its title, and its series."""
    plays = in_a_row(played, session_key="js_1", item_id="testseries", season_number=None, episode_number=None)
    assert count_of(WHOLE_SERIES, shelf, plays) == counts
    assert count_of(WHOLE_SEASONS, shelf, plays) == counts


def test_two_series_without_a_name_are_two():
    nameless = [held_episode(n, series_id=series_id, item_id=f"{series_id}-{n}", series_key=None) for series_id in "ab" for n in (1, 2, 3)]
    assert count_of(WHOLE_SERIES, nameless, in_a_row(nameless)) == 2
    assert count_of(WHOLE_SERIES, nameless, in_a_row(nameless[:3])) == 1


def test_a_film_whose_id_went_to_an_episode_proves_nothing_of_it():
    """They last the same, to the second."""
    season = a_season(1, 2, 3)
    [film] = in_a_row(season[2:], item_type="Movie", item_name="Test Movie", series_id=None, series_name=None, season_number=None, episode_number=None)
    assert count_of(WHOLE_SERIES, season, [*in_a_row(season[:2]), film]) == 0


def test_a_season_numbered_anew_does_not_prove_the_episode_it_gained():
    """The first was missing: it takes the place of another, whose former title stays on the shelves for a week."""
    gone = a_season(1, 2, 3, missed_readings=9)
    now = [held_episode(n + 1, name=f"Story 1 {n}", item_id=f"new-{n}", runtime_ticks=gone[n - 1].runtime_ticks) for n in (1, 2, 3)]
    prologue = held_episode(1, name="Prologue", item_id="new-0", runtime_ticks=SECOND)
    watched = in_a_row([*gone, *now])
    assert count_of(WHOLE_SERIES, [*gone, prologue, *now], watched) == 0
    assert count_of(WHOLE_SERIES, [prologue, *now], watched) == 0
    assert count_of(WHOLE_SERIES, [*gone, prologue, *now], [*watched, *in_a_row([prologue])]) == 1


def test_a_copy_in_another_language_is_the_same_episode():
    """Dubbed, it lasts another time: the number of the series says enough."""
    french = [held_episode(n, name=f"Histoire {n}", series_id="fr", item_id=f"fr-{n}", tmdb_id=7, runtime_ticks=n * SECOND) for n in (1, 2, 3)]
    english = a_season(1, 2, 3, tmdb_id=7)
    assert count_of(WHOLE_SERIES, [*english, *french], in_a_row(english)) == 1
