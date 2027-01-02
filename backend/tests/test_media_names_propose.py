"""The names proposed for a selection: the title, the season and the episodes, and what is to be checked."""
import pytest

from constants.media_names import State, Why
from services.duplicate_versions import BY_CUT, read_cuts, why_not_copies
from services.media_names import _catalogue
from services.media_names._catalogue import choose
from tests._names_bench import FakeTmdb, fake_tmdb, proposed  # noqa: F401 -- a fixture

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("fake_tmdb")]
SEASON = "Test Show (2005)/Season 01/"


def _lines(proposal) -> list[tuple]:
    return [(one.name, one.state, one.why) for one in proposal.files]


async def test_a_season_is_named_from_its_folders(db_session):
    told = await proposed(db_session, [SEASON + "show.s01e01.1080p.mkv", SEASON + "show.s01e03.mkv"])

    assert _lines(told) == [
        ("Test Show - S01E01 - Part 1.1.mkv", State.SURE, None), ("Test Show - S01E03 - Part 1.3.mkv", State.SURE, None),
    ]
    [title] = told.titles
    assert (title.found["id"], title.is_sure, [one["number"] for one in title.seasons]) == (1, True, [1, 2, 3])
    assert [one["number"] for one in title.missing] == [2, 4, 5, 6, 7, 8, 9]
    assert (told.is_silent, told.is_partial) == (False, False)


@pytest.mark.parametrize(("path", "name"), [
    # A folder of downloads tells nothing of what is in it.
    ("Complete/Test.Show.S02E03.MULTi.1080p.mkv", "Test Show - S02E03 - Part 2.3.mkv"),
    ("Test.Show.S02.MULTi.1080p/test.show.s02e03.mkv", "Test Show - S02E03 - Part 2.3.mkv"),
    ("[Team] Test Show - 2x03 [1080p].mkv", "Test Show - S02E03 - Part 2.3.mkv"),
    # The name of a folder in the language titles are looked up in, or in that of origin.
    ("The Spectacle/Saison 1/Episode 2.mkv", "Le Spectacle - S01E02 - Part 1.2.mkv"),
    # The folder of a whole series is not for its first season alone, and a series of one season needs not tell it.
    ("Test.Show.S01-S03.1080p/test.show.s02e01.mkv", "Test Show - S02E01 - Part 2.1.mkv"),
    ("The Spectacle - Episode 2.mkv", "Le Spectacle - S01E02 - Part 1.2.mkv"),
    # Two episodes in a file.
    (SEASON + "show.s01e01-e02.mkv", "Test Show - S01E01-E02 - Part 1.1 + Part 1.2.mkv"),
    ("Test Show/Season 01/show.s01e01.mkv", "Test Show - S01E01 - Part 1.1.mkv"),
    # Below the folder of the series, a short number is a season: the closest to the file counts.
    ("Test Show (2005)/2/Episode 3.mkv", "Test Show - S02E03 - Part 2.3.mkv"),
    ("Test Show (2005)/Season 01/3/Episode 2.mkv", "Test Show - S03E02 - Part 3.2.mkv"),
    ("24/Episode 3.mkv", "24 - S01E03 - Part 1.3.mkv"),
    # By the day it was aired.
    ("Test.Daily.2024.03.05.1080p.mkv", "Test Daily - S2024E05 - Part 2024.5.mkv"),
    ("Test.Show.2007.03.04.mkv", "Test Show - S03E04 - Part 3.4.mkv"),
    # Films.
    ("Test.Movie.2019.MULTi.1080p.mkv", "Test Movie (2019).mkv"),
    ("Test Movie (1984)/tm-1080p.mkv", "Test Movie (1984).mkv"),
    # Dated by another country, or the only one of that year.
    ("Test.Movie.1985.avi", "Test Movie (1984).avi"),
    ("Le.Voyage.2001.mkv", "Le Voyage (2001).mkv"),
])
async def test_what_a_name_and_its_folders_tell_gives_the_name(db_session, path, name):
    assert _lines(await proposed(db_session, [path])) == [(name, State.SURE, None)]


@pytest.mark.parametrize(("path", "name", "why"), [
    # Two films of this name.
    ("Test.Movie.mkv", "Test Movie (2019).mkv", Why.TITLE_UNSURE),
    # A folder of a kind of films is not the title of what it holds, even when there is such a film.
    ("Action/Unheard Of.mkv", None, Why.TITLE_UNKNOWN),
    ("Test Show (2005)/Season 01/show.s02e03.mkv", "Test Show - S02E03 - Part 2.3.mkv", Why.SEASON_DIFFERS),
    ("Test Show (2005)/Episode 3.mkv", "Test Show - S01E03 - Part 1.3.mkv", Why.SEASON_GUESSED),
    (SEASON + "show.s01e10.mkv", "Test Show - S01E10 - Épisode 10.mkv", Why.NOT_ON_TMDB),
    (SEASON + "show.s01e09-e10.mkv", "Test Show - S01E09-E10 - Part 1.9.mkv", Why.NOT_ON_TMDB),
    (SEASON + "05 - Pilot.mkv", "Test Show - S01E05 - Part 1.5.mkv", Why.NUMBER_ALONE),
    (SEASON + "pilot.mkv", "Test Show - S01E01 - Part 1.1.mkv", Why.BY_ORDER),
    # The title of an episode, were it also that of another series.
    (SEASON + "The Spectacle.mkv", "Test Show - S01E01 - Part 1.1.mkv", Why.BY_ORDER),
    # The tenth of the series, in its second season.
    ("Test Show - Episode 11.mkv", "Test Show - S02E02 - Part 2.2.mkv", Why.COUNTED_ON),
    ("Test.Daily.2024.04.05.mkv", None, Why.NO_NUMBER),
])
async def test_what_is_not_certain_is_to_be_checked(db_session, path, name, why):
    assert _lines(await proposed(db_session, [path])) == [(name, State.UNKNOWN if name is None else State.CHECK, why)]


async def test_a_daily_show_is_of_the_season_of_its_year_before_the_first_day_of_it(db_session):
    [one] = (await proposed(db_session, ["Test.Daily.2024.02.05.mkv"])).files
    assert (one.season, one.first) == (2024, None)


@pytest.mark.parametrize(("path", "missing"), [
    (SEASON + "show.s01e01-e08.mkv", [9]), ("Test.Future.S01E01.mkv", []),
])
async def test_the_episodes_missing_are_those_aired_that_no_file_is(db_session, path, missing):
    [title] = (await proposed(db_session, [path])).titles
    assert [one["number"] for one in title.missing] == missing


async def test_a_file_that_bears_its_name_already(db_session):
    told = await proposed(db_session, [SEASON + "Test Show - S01E01 - Part 1.1.mkv", "Test Movie (2019).mkv"])
    assert [one.state for one in told.files] == [State.DONE, State.DONE]


async def test_bare_numbers_make_episodes_of_a_whole_folder(db_session):
    told = await proposed(db_session, [f"Downloads/Test Show - {n:02d}.mkv" for n in (1, 2, 3)])
    assert [one.name for one in told.files] == [f"Test Show - S01E0{n} - Part 1.{n}.mkv" for n in (1, 2, 3)]


async def test_bare_numbers_that_go_on_from_one_season_to_the_next(db_session):
    told = await proposed(db_session, [f"[Team] Test Show - {n:03d} [1080p].mkv" for n in (9, 10, 26)])
    assert [(one.season, one.first, one.why) for one in told.files] == [
        (1, 9, Why.SEASON_GUESSED), (2, 1, Why.COUNTED_ON), (3, 5, Why.COUNTED_ON),
    ]


async def test_films_numbered_by_their_title_are_no_episodes(db_session):
    told = await proposed(db_session, ["Test Movie 1.mkv", "Test Movie 2.mkv"])
    assert [title.is_series for title in told.titles] == [False, False]


async def test_the_files_without_a_number_take_those_left_in_the_order_of_the_list(db_session):
    told = await proposed(db_session, [SEASON + name for name in ("a.mkv", "show.s01e02.mkv", "b.mkv")])
    assert [(one.first, one.why) for one in told.files] == [(1, Why.BY_ORDER), (2, None), (3, Why.BY_ORDER)]


async def test_more_files_than_episodes_left_are_not_given_one(db_session):
    told = await proposed(db_session, [f"The Spectacle/Saison 1/{letter}.mkv" for letter in "abcd"])
    assert [(one.first, one.why) for one in told.files][-1] == (None, Why.NO_NUMBER)


async def test_a_season_numbered_from_the_first_episode_of_the_series(db_session):
    told = await proposed(db_session, [f"Test Show (2005)/Season 03/show.e{n}.mkv" for n in (22, 23)])
    assert [(one.season, one.first, one.why) for one in told.files] == [(3, 1, Why.COUNTED_ON), (3, 2, Why.COUNTED_ON)]


@pytest.mark.parametrize("names", [["show.e22.mkv"], ["show.s03e22.mkv", "show.s03e23.mkv"], ["show.e22.mkv", "show.e02.mkv"]])
async def test_a_number_past_the_end_is_kept_when_nothing_says_that_it_counts_from_the_start(db_session, names):
    told = await proposed(db_session, ["Test Show (2005)/Season 03/" + name for name in names])
    assert (told.files[0].season, told.files[0].first, told.files[0].why) == (3, 22, Why.NOT_ON_TMDB)


async def test_numbers_that_the_season_has_are_its_own(db_session):
    """The tenth of a season of twelve, where the series has nine before: it does not count from its start."""
    told = await proposed(db_session, [f"Test Show (2005)/Season 02/show.e{n}.mkv" for n in (10, 11)])
    assert [(one.first, one.why) for one in told.files] == [(10, None), (11, None)]


async def test_several_titles_in_one_folder_are_told_apart(db_session):
    told = await proposed(db_session, [
        "Test.Show.S01E01.mkv", "Test.Movie.2019.mkv", "The.Spectacle.S01E01.mkv", "Test.Show.S01E02.mkv", "Unheard.Of.2020.mkv",
    ])

    assert [one.title for one in told.files] == [0, 1, 2, 0, 3]
    assert [title.found and title.found["title"] for title in told.titles] == ["Test Show", "Test Movie", "Le Spectacle", None]
    assert [title.searched for title in told.titles] == ["Test Show", "Test Movie", "The Spectacle", "Unheard Of"]


async def test_a_folder_and_a_name_that_tell_two_titles_are_to_be_checked(db_session):
    told = await proposed(db_session, ["Test Show (2005)/Season 01/The.Spectacle.S01E01.mkv"])
    assert (told.files[0].why, told.titles[0].is_sure, len(told.titles[0].others)) == (Why.TITLE_UNSURE, False, 1)


async def test_what_is_chosen_by_hand_wins(db_session):
    spectacle = {"id": 2, "is_series": True, "title": "Le Spectacle", "year": 2019}
    paths = [SEASON + f"show.s01e0{n}.mkv" for n in (1, 2, 3, 4, 5)]

    told = await proposed(
        db_session, paths, season=2, start=5, files={1: {"title": spectacle, "season": 1}, 2: {"skips_one": True}, 3: {"holds_two": True}},
    )

    assert [(one.season, one.first, one.last) for one in told.files] == [(2, 5, 5), (1, 5, 5), (2, 8, 8), (2, 9, 10), (2, 11, 11)]
    assert [one.name for one in told.files][1] == "Le Spectacle - S01E05 - Épisode 5.mkv"
    assert [one.state for one in told.files] == [State.SURE, State.CHECK, State.SURE, State.SURE, State.SURE]


async def test_a_title_typed_by_hand_needs_nothing_of_tmdb(db_session, fake_tmdb):  # noqa: F811
    typed = {"is_series": True, "title": "Home Videos", "year": None}
    told = await proposed(db_session, ["trip/day 01.mkv", "trip/day 02.mkv"], title=typed, season=1)

    assert _lines(told) == [("Home Videos - S01E01.mkv", State.SURE, None), ("Home Videos - S01E02.mkv", State.SURE, None)]
    assert fake_tmdb.asked == []


async def test_a_title_typed_by_hand_numbers_what_says_nothing(db_session):
    typed = {"is_series": True, "title": "Home Videos"}
    told = await proposed(db_session, ["trip/beach.mkv", "trip/cake.mkv"], title=typed, season=1)
    assert [(one.first, one.why) for one in told.files] == [(1, Why.BY_ORDER), (2, Why.BY_ORDER)]
    told = await proposed(db_session, ["trip/day 07.mkv"], title=typed, season=1)
    assert [(one.first, one.why) for one in told.files] == [(7, Why.NUMBER_ALONE)]


async def test_a_file_has_its_title_before_that_of_all(db_session):
    show, spectacle = ({"id": n, "is_series": True, "title": title} for n, title in ((1, "Test Show"), (2, "Le Spectacle")))
    told = await proposed(db_session, ["any 2.mkv", "any 3.mkv", "other.mkv"], title=show, season=1, files={2: {"title": spectacle}})
    assert _lines(told) == [
        ("Test Show - S01E02 - Part 1.2.mkv", State.SURE, None), ("Test Show - S01E03 - Part 1.3.mkv", State.SURE, None),
        ("Le Spectacle - S01E01 - Part 1.1.mkv", State.CHECK, Why.BY_ORDER),
    ]


async def test_the_page_can_say_that_films_are_episodes(db_session):
    told = await proposed(db_session, ["Test Show 1.mkv", "Test Show 2.mkv"], is_series=True)
    assert [one.name for one in told.files] == ["Test Show - S01E01 - Part 1.1.mkv", "Test Show - S01E02 - Part 1.2.mkv"]


async def test_the_page_can_say_that_episodes_are_films(db_session):
    told = await proposed(db_session, ["Test Movie 01.mkv", "Test Movie 02.mkv"], is_series=False)
    assert [title.is_series for title in told.titles] == [False, False]


async def test_the_models_and_the_changes_shown_by_the_page_are_used(db_session):
    naming = {"series": "{title} {season}x{episode} {quality} {audio} [{date}]", "movie": "{title} [{quality}]", "digits": 3}
    told = await proposed(
        db_session, [SEASON + "show.s01e01.VOSTFR.1080p.mkv", "Test.Movie.2019.2160p.mkv"], naming=naming, find="Test", replace="My",
    )
    assert [one.name for one in told.files] == ["My Show 01x001 1080p VOSTFR [2005-03-01].mkv", "My Movie [4K].mkv"]


async def test_two_files_never_bear_one_name(db_session):
    told = await proposed(
        db_session, ["Test.Movie.2019.1080p.mkv", "Test.Movie.2019.720p.mkv", SEASON + "show.s01e01.mkv", "Test.Movie.1984.mkv"],
        there={"": ["test movie (1984).MKV"], SEASON: ["Test Show - S01E02 - Part 1.2.mkv"]},
    )
    assert [one.why for one in told.files] == [Why.SAME_NAME, Why.SAME_NAME, None, Why.NAME_TAKEN]


async def test_a_name_that_another_file_of_the_selection_leaves_is_free(db_session):
    """A season numbered one too far: each takes the name of the next."""
    names = [f"Test Show - S01E0{n} - Part 1.{n}.mkv" for n in (2, 3)]
    told = await proposed(db_session, [SEASON + name for name in names], start=1, there={SEASON: names})
    assert [(one.name, one.state) for one in told.files] == [("Test Show - S01E01 - Part 1.1.mkv", State.SURE), (names[0], State.SURE)]


async def test_the_parts_of_a_film_say_which(db_session):
    told = await proposed(db_session, ["Test.Movie.2019.CD1.avi", "Test.Movie.2019.CD2.avi"])
    assert _lines(told) == [("Test Movie (2019) - cd1.avi", State.SURE, None), ("Test Movie (2019) - cd2.avi", State.SURE, None)]
    # Alone, it may be in the title of the film. Of an episode, no part is read by the media server.
    told = await proposed(db_session, ["Test.Movie.2019.Part.1.avi", "Test.Show.S01E01.CD1.avi", "Test.Show.S01E01.CD2.avi"])
    assert [one.why for one in told.files] == [None, Why.SAME_NAME, Why.SAME_NAME]
    assert told.files[0].name == "Test Movie (2019).avi"


@pytest.mark.parametrize(("name", "language", "named"), [
    ("Test.Movie.2019.Extended.1080p.mkv", "fr-FR", "Test Movie (2019) - Version longue.mkv"),
    ("Test.Movie.2019.Extended.1080p.mkv", "de-DE", "Test Movie (2019) - Extended Cut.mkv"),
    ("Test.Movie.2019.Directors.Cut.mkv", "en-US", "Test Movie (2019) - Director's Cut.mkv"),
    # Several of them, and one that has no name of its own.
    ("Test.Movie.2019.Unrated.3D.HSBS.mkv", "fr-FR", "Test Movie (2019) - Version non censurée 3D.mkv"),
    ("Test.Movie.2019.PRODUCER'S.CUT.mkv", "fr-FR", "Test Movie (2019) - Producer's Cut.mkv"),
    # Said by the title, and not by the release.
    ("Test.Movie.3D.2019.1080p.mkv", "fr-FR", "Test Movie (2019).mkv"),
    ("Test.Movie.2019.1080p.mkv", "fr-FR", "Test Movie (2019).mkv"),
])
async def test_the_cut_of_a_film_stays_at_the_end_of_its_name(db_session, name, language, named):
    film = {"id": 10, "is_series": False, "title": "Test Movie", "year": 2019}
    told = await proposed(db_session, [name], language=language, title=film)
    assert told.files[0].name == named
    # Its name given, the same is read again and nothing is added.
    again = await proposed(db_session, [named], language=language, title=film)
    assert _lines(again) == [(named, State.DONE, None)]
    assert read_cuts(named) == [] or why_not_copies({"name": named}, {"name": "Test Movie (2019).mkv"}) == BY_CUT


async def test_two_cuts_of_a_film_do_not_bear_one_name(db_session):
    film = {"id": 10, "is_series": False, "title": "Test Movie 3D", "year": 2019}
    told = await proposed(db_session, ["Test.Movie.3D.2019.mkv", "Test.Movie.3D.2019.3D.mkv"], title=film)
    assert [(one.name, one.why) for one in told.files] == [("Test Movie 3D (2019).mkv", None), ("Test Movie 3D (2019) - 3D.mkv", None)]


@pytest.mark.parametrize("status_code", [401, 429, 500])
async def test_tmdb_without_an_answer_is_never_taken_for_a_no(db_session, fake_tmdb, status_code):  # noqa: F811
    fake_tmdb.status_code = status_code
    told = await proposed(db_session, [SEASON + "show.s01e25.mkv", "Test.Movie.2019.mkv", "Season 01/05.mkv"])

    assert told.is_silent
    assert _lines(told) == [
        ("Test Show - S01E25.mkv", State.CHECK, Why.TMDB_SILENT),
        ("Test Movie (2019).mkv", State.CHECK, Why.TMDB_SILENT),
        # No title was read: there was nothing to ask.
        (None, State.UNKNOWN, Why.TITLE_UNKNOWN),
    ]
    fake_tmdb.status_code = 200
    assert not (await proposed(db_session, [SEASON + "show.s01e01.mkv"])).is_silent


async def test_tmdb_that_does_not_answer_is_not_asked_for_each_file(db_session, fake_tmdb):  # noqa: F811
    """Each question would wait as long for nothing."""
    fake_tmdb.status_code = 500
    told = await proposed(db_session, [f"Test.Movie.{year}.mkv" for year in range(1990, 2002)])
    assert len(fake_tmdb.asked) <= 4
    assert {one.why for one in told.files} == {Why.TMDB_SILENT}


@pytest.mark.parametrize(("words", "year", "titles", "best", "is_sure"), [
    ("Amelie & Co", None, [("Amélie and Co!", "2001")], 0, True),
    # The year tells two films of one name apart, whichever is the best known.
    ("Test Movie", 1984, [("Test Movie", "1985"), ("Test Movie", "1984")], 1, True),
    # Found by another of its titles: the only answer, and of that year.
    ("Test Journey", 2001, [("Le Voyage", "2001")], 0, True),
    ("Test Journey", 2001, [("Le Voyage", "2001"), ("Le Trajet", "2001")], 0, False),
    ("Test Journey", 2001, [("Le Voyage", "1990")], 0, False),
    ("Test Journey", None, [("Le Voyage", "2001")], 0, False),
    ("Test Movie", 2020, [("Another", "2020"), ("Test Movie", "1984")], 0, False),
    ("Test Movie", None, [], None, False),
])
async def test_the_title_meant_among_those_tmdb_gives(words, year, titles, best, is_sure):
    results = [{"id": n, "title": title, "original": "", "year": day} for n, (title, day) in enumerate(titles)]
    found = choose(results, words, year)
    assert (found.best and found.best["id"], found.is_sure) == (best, is_sure)


async def test_the_only_title_of_a_year_is_not_taken_for_a_film_dated_by_another_country(db_session, fake_tmdb):  # noqa: F811
    fake_tmdb.films[14] = ("Le making of de Test Movie", "Le making of de Test Movie", "2020-02-01")
    told = await proposed(db_session, ["Test.Movie.2020.1080p.mkv"])
    # The likeliest, and to be checked: it could be the other one.
    assert _lines(told) == [("Test Movie (2019).mkv", State.CHECK, Why.TITLE_UNSURE)]
    del fake_tmdb.films[14]
    _catalogue._ANSWERS.clear()
    assert _lines(await proposed(db_session, ["Test.Movie.2020.1080p.mkv"])) == [("Test Movie (2019).mkv", State.SURE, None)]
    # Of a title TMDB has under another name, the only answer of that year still is the one.
    fake_tmdb.films = {12: fake_tmdb.films[12]}
    told = await proposed(db_session, ["Voyage.2001.mkv"])
    assert _lines(told) == [("Le Voyage (2001).mkv", State.SURE, None)]


@pytest.mark.parametrize("words", ["S2", "2nd Season", "Season 2"])
async def test_a_season_beside_a_bare_number_is_that_of_the_episode(db_session, words):
    told = await proposed(db_session, [f"Test Show {words} - 0{n}.mkv" for n in (5, 6)])
    assert _lines(told) == [(f"Test Show - S02E0{n} - Part 2.{n}.mkv", State.SURE, None) for n in (5, 6)]


async def test_tmdb_silent_about_the_episodes_of_a_title_that_is_known(db_session, fake_tmdb):  # noqa: F811
    fake_tmdb.status_code = 500
    told = await proposed(db_session, [SEASON + "show.s01e01.mkv"], title={"id": 1, "is_series": True, "title": "Test Show"})
    assert _lines(told) == [("Test Show - S01E01.mkv", State.CHECK, Why.TMDB_SILENT)]


async def test_without_a_key_nothing_is_asked(db_session, fake_tmdb, monkeypatch):  # noqa: F811
    monkeypatch.setattr("services.tmdb._cached_key", "")
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    told = await proposed(db_session, ["Test.Movie.2019.mkv", "Test.Show.S01E01.mkv"], questions=1)
    assert (told.is_silent, told.is_partial, fake_tmdb.asked) == (True, False, [])
    assert [one.name for one in told.files] == ["Test Movie (2019).mkv", "Test Show - S01E01.mkv"]


async def test_the_same_questions_are_asked_once(db_session, fake_tmdb):  # noqa: F811
    paths = [SEASON + f"show.s01e0{n}.mkv" for n in range(1, 9)]
    await proposed(db_session, paths)
    asked = len(fake_tmdb.asked)
    await proposed(db_session, paths, find="Show", replace="Series")
    assert (asked, len(fake_tmdb.asked)) == (4, 4)
    # The folder and the files bear one title.
    fake_tmdb.asked.clear()
    await proposed(db_session, ["The Spectacle/Season 1/the.spectacle.s01e01.mkv"])
    assert len(fake_tmdb.asked) == 3


async def test_a_page_with_too_many_titles_is_answered_in_several_times(db_session):
    paths = [f"Unheard Of {word}.mkv" for word in ("A", "B", "C", "D")] + ["Test.Movie.2019.mkv"]
    states = []
    for _ in range(4):
        told = await proposed(db_session, paths, questions=2)
        states.append(sum(one.state is State.WAITING for one in told.files))
        assert told.is_partial is (states[-1] > 0)
    assert states == sorted(states, reverse=True)
    assert states[-1] == 0


@pytest.mark.parametrize("path", [
    "Test Show (2005)/backdrops/theme.mp4", "backdrops/Test Show.mp4", "Test Movie (2019)/Featurettes/Test Movie.mkv",
    "Test.Movie.2019-trailer.mkv", "Test.Movie.2019/sample.mkv", "Test.Movie.2019.sample.mkv",
    "Test Show/Extras/Test Show S01E01 Making of.mkv", "Test Movie (2019)/Shorts/Test.Movie.2019.mkv",
    "Test Movie/Shorts/Test.Movie.2019.mkv", "Films/Trailers/Test Movie (2019).mkv",
    # Of the very name of their folder, or kept by season.
    "Test Movie (2019)/Deleted Scenes/Deleted Scenes.mkv", "Test Movie/Bonus/Bonus 1080p.mkv", "Test Show (2005)/Extras/Season 1/S01E01 - Set.mkv",
])
async def test_an_extra_keeps_its_name(db_session, fake_tmdb, path):  # noqa: F811
    told = await proposed(db_session, [path, "Test.Movie.2019.1080p.mkv"])
    assert (told.files[0].name, told.files[0].state, told.files[0].why) == (None, State.UNKNOWN, Why.BONUS)
    assert told.files[1].name == "Test Movie (2019).mkv"
    # Somebody can still name it.
    chosen = {0: {"title": {"id": 10, "is_series": False, "title": "Test Movie", "year": 2019}}}
    assert (await proposed(db_session, [path], files=chosen)).files[0].name == f"Test Movie (2019).{path[-3:]}"


@pytest.mark.parametrize("path", [
    "The.Interview.2019.mkv", "Shorts/Test.Movie.2019.mkv", "Test.Movie.2019.Short.mkv", "Test.Movie.2019.x264-SCENE.mkv",
    "crime-scene.mkv", "the-interview.mkv", "Test Show/Season 1/test.show.s01e02-short.mkv", "Test Show-S01E03-Deleted.mkv",
    # All in one place: a show, or a film, of a name that extras bear too.
    "Series/Extras/Season 1/Extras - S01E01.mkv", "Series/Extras/Extras.S01E01.mkv", "Films/Bonus/Bonus (2015).mkv",
])
async def test_a_film_or_an_episode_is_not_taken_for_an_extra(db_session, fake_tmdb, path):  # noqa: F811
    assert (await proposed(db_session, [path])).files[0].why is not Why.BONUS


async def test_tmdb_silent_at_the_second_question_makes_nothing_certain(db_session, fake_tmdb, monkeypatch):  # noqa: F811
    fake_tmdb.films = {14: ("Le making of de Test Movie", "Le making of de Test Movie", "2020-02-01")}
    asked = fake_tmdb.get

    async def then_silent(url, **more):
        fake_tmdb.status_code = 500 if fake_tmdb.asked else 200
        return await asked(url, **more)

    monkeypatch.setattr(fake_tmdb, "get", then_silent)
    told = await proposed(db_session, ["Test.Movie.2020.mkv"])
    assert (told.files[0].state, told.files[0].why) == (State.CHECK, Why.TMDB_SILENT)


@pytest.mark.parametrize("ending", ["interview", "scene", "short", "deleted", "other", "trailer"])
async def test_beside_its_film_an_extra_is_told_by_the_end_of_its_name(db_session, ending):
    """Taken for another copy of the film, it would get its name, and be ticked."""
    film, extra = "Test Movie (2019)/Test Movie (2019).mkv", f"Test Movie (2019)/Test Movie (2019)-{ending}.mp4"
    told = await proposed(db_session, [film, extra])
    assert [(one.state, one.why) for one in told.files] == [(State.DONE, None), (State.UNKNOWN, Why.BONUS)]
    # The film may not be in the selection.
    there = {"Test Movie (2019)": ["Test Movie (2019).mkv", f"Test Movie (2019)-{ending}.mp4"]}
    assert (await proposed(db_session, [extra], there=there)).files[0].why is Why.BONUS


async def test_the_only_number_of_a_name_is_that_of_its_episode(db_session):
    """Read as their season too, these would be S01E01, S02E02 and S03E03, and ticked."""
    chosen = {"id": 1, "is_series": True, "title": "Test Show", "year": 2005}
    names = [f"Test Show Second Season - 0{n}.mkv" for n in (1, 2, 3)]
    told = await proposed(db_session, names, title=chosen)
    assert [(one.name, one.state) for one in told.files] == [
        (f"Test Show - S01E0{n} - Part 1.{n}.mkv", State.CHECK) for n in (1, 2, 3)
    ]


async def test_the_folder_that_says_more_of_the_title_comes_first(db_session, fake_tmdb):  # noqa: F811
    fake_tmdb.series[6] = ("Test Show and the Long Name", "Test Show and the Long Name", "2012-01-01", {1: 3})
    told = await proposed(db_session, [f"Test Show and the Long Name/Test Show - 0{n}.mkv" for n in (1, 2)])
    assert [one.name for one in told.files] == [f"Test Show and the Long Name - S01E0{n} - Part 1.{n}.mkv" for n in (1, 2)]


@pytest.mark.parametrize(("path", "audio"), [
    ("Test.Show.S02E03.MULTi.VFF.1080p.mkv", "MULTI VFF"),
    # The folder of the release tells it for its files, the closest one first.
    ("Test.Show.S02.VOSTFR.1080p/test.show.s02e03.mkv", "VOSTFR"),
    ("Test.Show.S01-S03.MULTI/Test.Show.S02.FRENCH/test.show.s02e03.mkv", "FRENCH"),
    ("Test.Show.S02E03.VOF.mkv", "VOF"),
    # A title is not a language.
    ("The.Italian.Job/The.English.Title.mkv", ""),
    ("The.Italian.Job.2003.1080p.mkv", ""),
    # Nor is a word of the title of an episode, which goes on after it.
    ("Test.Show.S02E03.The.French.Lesson.1080p.mkv", ""),
    ("Test.Show.S02E03.French.1080p.mkv", "FRENCH"),
    ("Test.Show.S02E03.French-TEAM.mkv", "FRENCH"),
    ("Test.Show.S02E03.FRENCH.LD.DVDRip.mkv", "FRENCH"),
    ("Test.Show.S02E03.Multi.Something.mkv", "MULTI"),
])
async def test_the_language_a_release_announces(db_session, fake_tmdb, path, audio):  # noqa: F811
    fake_tmdb.films[20] = ("The Italian Job", "The Italian Job", "2003-05-01")
    fake_tmdb.films[21] = ("The English Title", "The English Title", "1996-01-01")
    assert (await proposed(db_session, [path])).files[0].audio == audio


async def test_a_season_tmdb_does_not_have_is_to_be_checked(db_session, fake_tmdb):  # noqa: F811
    told = await proposed(db_session, ["Test.Show.S17E41.MULTi.1080p.mkv"])
    assert _lines(told) == [("Test Show - S17E41 - Épisode 41.mkv", State.CHECK, Why.SEASON_NOT_ON_TMDB)]


async def test_a_season_counted_as_on_another_site(db_session, fake_tmdb):
    fake_tmdb.orders[1] = ("As elsewhere", 7, {16: 50, 17: 45})
    told = await proposed(db_session, [f"Test.Show.S17E{n}.mkv" for n in (41, 42)])
    assert _lines(told) == [
        (f"Test Show - S17E{n} - Elsewhere 17.{n}.mkv", State.CHECK, Why.OTHER_ORDER) for n in (41, 42)
    ]
    assert told.titles[0].missing == []


@pytest.mark.parametrize("order", [
    # It stops before this episode, has no such season, or counts no seasons.
    ("Short", 7, {17: 40}), ("Another", 7, {3: 50}), ("Absolute", 2, {17: 99}), ("Story", 5, {17: 99}),
])
async def test_an_order_that_does_not_fit_gives_no_title(db_session, fake_tmdb, order):
    fake_tmdb.orders[1] = order
    told = await proposed(db_session, ["Test.Show.S17E41.mkv"])
    assert _lines(told) == [("Test Show - S17E41 - Épisode 41.mkv", State.CHECK, Why.SEASON_NOT_ON_TMDB)]


async def test_the_title_an_episode_has_is_kept_when_tmdb_gives_none(db_session, fake_tmdb):
    """Put in order by hand, a season TMDB counts otherwise would lose all its titles."""
    names = ["Test Show - S17E01 - The First.mkv", "Test Show - S17E02 - 1080p.mkv", "Test.Show.S17E03.The.Third.1080p.mkv"]
    told = await proposed(db_session, names)
    assert _lines(told) == [
        (names[0], State.DONE, Why.SEASON_NOT_ON_TMDB),
        *((f"Test Show - S17E0{n} - Épisode {n}.mkv", State.CHECK, Why.SEASON_NOT_ON_TMDB) for n in (2, 3)),
    ]
    _catalogue._ANSWERS.clear()
    fake_tmdb.status_code = 500
    chosen = {"id": 1, "is_series": True, "title": "Test Show", "year": 2005}
    [silent] = (await proposed(db_session, names[:1], title=chosen)).files
    assert (silent.name, silent.state) == (names[0], State.DONE)
