"""What proves that what was played and a title of the library are the same work."""
import pytest

from services.title_evidence import (
    Clues,
    are_same_files,
    compare_series,
    plain,
    same_film,
)

SECOND = 10_000_000
MINUTE = 60 * SECOND


def _clues(title=None, runtime=None, file=None) -> Clues:
    return Clues.of([title], [runtime], [file])


def _series(*pairs) -> list[tuple[Clues, Clues]]:
    """``(played, listed)`` episodes, each side given as a title or as a tuple of clues."""
    return [tuple(_clues(*(side if isinstance(side, tuple) else (side,))) for side in pair) for pair in pairs]


ALIKE, OTHER = ("The Harbour", "The Harbour"), ("The Harbour", "The Lighthouse")


@pytest.mark.parametrize(("pairs", "same"), [
    ([ALIKE], True),
    ([("The Harbour", "the HARBOUR !")], True),
    ([OTHER], False),
    ([ALIKE, OTHER], True),  # a series of two episodes, one retitled: exactly half
    ([ALIKE, OTHER, OTHER], False),
    ([ALIKE] * 12 + [OTHER] * 12, True),
    ([ALIKE] * 11 + [OTHER] * 13, False),
    ([("海辺の町", "海辺の町")], True),
    ([("海辺の町", "山の上")], False),
    # Nobody's title, in any language, is no proof either way.
    ([("Episode 1", "Episode 1"), ("Épisode 2", "Episode 2"), ("第3話", "第3話"), ("Pilot", "Pilot")], None),
    ([(None, "The Harbour"), ("The Harbour", None), ("4", "The Harbour")], None),
    ([("Episode 1", "The Harbour"), ("Episode 2", "The Lighthouse"), ALIKE], True),
    ([], None),
])
def test_the_titles_of_its_episodes_tell_a_series(pairs, same):
    assert compare_series(_series(*pairs)).same is same


def _timed(gaps, *, step=7, titles=("Episode", "Episode")):
    """Episodes of 24 minutes, ``step`` seconds more each time, listed ``gaps`` seconds away."""
    return _series(*(
        ((f"{titles[0]} {n}", 24 * MINUTE + n * step * SECOND), (f"{titles[1]} {n}", 24 * MINUTE + (n * step + gap) * SECOND))
        for n, gap in enumerate(gaps)
    ))


@pytest.mark.parametrize(("episodes", "same"), [
    (_timed([0, 1, 0]), True),
    (_timed([0, 0]), None),  # two lengths alike can be chance
    (_timed([0] * 24, step=0), None),  # so can a whole series of one length
    (_timed([3] * 24), None),  # near is not alike: a remake lasts as long
    (_timed([0] * 8 + [60] * 2), True),
    (_timed([0] * 7 + [60] * 3), None),
    # Titles in another language: the files are the same.
    (_timed([0] * 6, titles=("Histoire", "Geschichte")), True),
    (_timed([3] * 6, titles=("Histoire", "Geschichte")), False),
])
def test_the_runtimes_tell_a_series_only_to_the_second_and_when_they_vary(episodes, same):
    assert compare_series(episodes).same is same


def test_every_runtime_and_title_of_an_id_is_looked_at():
    """A file replaced under its id: neither the longest nor the last alone says it."""
    past = Clues.of(["Harbor", "The Harbour"], [24 * MINUTE, 23 * MINUTE], [])

    assert compare_series([(past, _clues("The Harbour"))]).same is True
    for runtime in (24 * MINUTE, 23 * MINUTE):
        assert compare_series(_series(ALIKE)).covers(Clues.of([], past.runtimes, []), _clues(None, runtime))


def test_a_file_name_anybody_can_bear_needs_its_runtime():
    past, bare = _clues(None, 24 * MINUTE, "S01E01.mkv"), _clues(None, None, "S01E01.mkv")

    assert compare_series([(past, bare)]).same is None
    assert compare_series([(past, _clues(None, 40 * MINUTE, "S01E01.mkv"))]).same is None
    assert compare_series([(past, _clues("The Lighthouse", 24 * MINUTE, "S01E01.mkv"))]).same is True


@pytest.mark.parametrize(("past", "now", "covered"), [
    (("The Harbour", 24 * MINUTE), ("The Harbour", 30 * MINUTE), True),
    (("The Harbour", 24 * MINUTE, "a.mkv"), ("The Lighthouse", None, "a.mkv"), True),
    (("Episode 5", 24 * MINUTE), ("The Lighthouse", 24 * MINUTE), True),
    (("Episode 5", 24 * MINUTE), ("The Lighthouse", 24 * MINUTE + 9 * SECOND), False),
    (("Episode 5", None), ("Episode 5", None), False),
    # The number given to another episode, which lasts as long.
    (("The Harbour", 24 * MINUTE), ("The Lighthouse", 24 * MINUTE), False),
])
def test_an_episode_of_the_same_series_still_has_to_be_that_one(past, now, covered):
    assert compare_series(_series(ALIKE)).covers(_clues(*past), _clues(*now)) is covered


def test_an_episode_retitled_is_known_by_its_runtime_once_the_files_are():
    past, now = _clues("Histoire 9", 24 * MINUTE), _clues("Geschichte 9", 24 * MINUTE)

    assert compare_series(_timed([0] * 3, titles=("Histoire", "Geschichte"))).covers(past, now)


def _files(*gaps, lengths=24, whole=False) -> list[tuple[Clues, Clues]]:
    """Episodes listed ``gaps`` seconds away from what was played, that hold to so many ``lengths``."""
    return [
        (_clues(f"Histoire {n}", MINUTE * 24 + 3 * (n % lengths) * SECOND + (0 if whole else 45)), _clues(
            f"Geschichte {n}", round(MINUTE * 24 + (3 * (n % lengths) + gap) * SECOND) + (0 if whole else 45),
        )) for n, gap in enumerate(gaps)
    ]


@pytest.mark.parametrize(("episodes", "is_akin", "same"), [
    (_files(*[0] * 4), True, True),
    (_files(*[0] * 3), True, False),
    (_files(*[0] * 6, lengths=3), True, True),  # three lengths, among as many episodes
    (_files(*[0] * 5, lengths=3), True, False),
    (_files(*[0] * 24, lengths=2), True, False),
    # Any series at all: two of one format share a few lengths.
    (_files(*[0] * 6), False, True),
    (_files(*[0] * 5), False, False),
    (_files(*[0] * 24, lengths=5), False, False),
    # To the tick: to the second, another series is never far.
    (_files(*[0.4] * 24), True, False),
    (_files(*[0] * 8, 60, 60), True, True),
    (_files(*[0] * 7, 60, 60, 60), True, False),
    # What a catalogue says is no length of a file.
    (_files(*[0] * 24, whole=True), True, False),
    # One episode played under two ids is one.
    (_files(*[0] * 3) * 2, True, False),
])
def test_the_files_tell_a_series_whatever_its_name(episodes, is_akin, same):
    assert are_same_files(episodes, len(episodes), is_akin=is_akin) is same


def test_half_of_the_episodes_played_have_to_be_there():
    assert are_same_files(_files(*[0] * 6), 12, is_akin=False)
    assert not are_same_files(_files(*[0] * 6), 13, is_akin=False)


@pytest.mark.parametrize("series", [[OTHER], []])
def test_no_episode_is_that_of_a_series_not_known_to_be_the_same(series):
    assert not compare_series(_series(*series)).covers(_clues(*ALIKE), _clues(*ALIKE))


@pytest.mark.parametrize(("file_name", "title", "seconds_apart", "same"), [
    ("Test Movie (2021).mkv", "Test Movie", 1800, True),  # a longer cut
    ("Test.Movie.2021.1080p.mkv", "Test Movie", None, True),
    ("Test Movie (1984).mkv", "Test Movie", 0, False),
    ("Test Movie (2020).mkv", "Test Movie", 0, True),  # released a year earlier elsewhere
    ("Test Movie (2020).mkv", "Test Movie", 9, False),
    ("Test Movie.mkv", "Test Movie", 1, True),
    ("Test Movie.mkv", "Test Movie", 2, False),
    ("Test Movie 1920x1080.mkv", "Test Movie", 0, True),
    (None, "Test Movie", 0, True),
    (None, "Test Movie", None, False),
    # A year that is part of the title says nothing of the film.
    ("Test Movie 2021.mkv", "Test Movie 2021", 9, False),
    ("Test Movie 1984.mkv", "Test Movie 1984", 0, True),
    ("Test Movie 1984 (2021).mkv", "Test Movie 1984", 9, True),
    ("Test Movie 2021 (2021).mkv", "Test Movie 2021", 9, True),
])
def test_a_film_is_known_by_the_year_of_its_file_or_by_its_runtime(file_name, title, seconds_apart, same):
    listed = None if seconds_apart is None else 120 * MINUTE + seconds_apart * SECOND
    past, now = _clues(title, 120 * MINUTE, file_name), _clues(title, listed)

    assert same_film(past, now, 2021) is same


def test_a_year_nobody_knows_leaves_the_runtime_to_tell():
    past = _clues("Test Movie", 120 * MINUTE, "Test Movie (1984).mkv")

    assert same_film(past, _clues("Test Movie", 120 * MINUTE), None)
    assert not same_film(past, _clues("Test Movie", 119 * MINUTE), None)


def test_a_name_is_compared_in_any_alphabet():
    assert plain("Tést-Series : 2") == plain("test series 2") == "testseries2"
    assert plain("海辺の町") and plain("海辺の町") != plain("山の上")
    assert plain(None) == ""
