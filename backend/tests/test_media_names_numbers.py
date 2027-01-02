"""The numbers of episodes that no season goes with: "[Team] Show - 12", "Show - 1101 VOSTFR", "Show.2of6"."""
import pytest

from constants.media_names import State, Why
from services.media_names._read import read_numbered_so
from tests._names_bench import FakeTmdb, fake_tmdb, proposed  # noqa: F401 -- a fixture

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("fake_tmdb")]
# One season of nine episodes.
SHOW = "[Team] The Spectacle"


def _places(proposal) -> list[tuple]:
    return [(one.season, one.first, one.state) for one in proposal.files]


async def test_the_opening_of_a_show_leaves_its_episodes_recognised(db_session):
    """A release on discs comes with its opening and its ending: only these are left aside."""
    episodes = [f"{SHOW} - 0{n} [BD 1080p].mkv" for n in (1, 2, 3)]
    told = await proposed(db_session, [*episodes, f"{SHOW} - NCOP1 [BD 1080p].mkv", f"{SHOW} - NCED1 [BD 1080p].mkv"])
    assert [one.first for one in told.files] == [1, 2, 3, None, None]
    assert [one.name for one in told.files][:2] == ["Le Spectacle - S01E01 - Part 1.1.mkv", "Le Spectacle - S01E02 - Part 1.2.mkv"]


@pytest.mark.parametrize(("name", "place"), [
    ("[Team] Test Show - 12 VOSTFR [1080p].mkv", (2, 3, State.CHECK)),
    ("[Team] Test Show - 12 [1080p].mkv", (2, 3, State.CHECK)),
    ("Test Show - 12 VOSTFR.mkv", (2, 3, State.CHECK)),
    ("[Team] Test Show - 05v2 [1080p].mkv", (1, 5, State.CHECK)),
    ("Test.Show.3of9.mkv", (1, 3, State.CHECK)),
    ("Test Show (3 sur 9).mkv", (1, 3, State.CHECK)),
])
@pytest.mark.parametrize("is_chosen", [False, True])
async def test_an_episode_alone_is_known_by_its_number(db_session, name, place, is_chosen):
    """By hand or not, the title changes nothing to what the name says."""
    title = {"id": 1, "is_series": True, "title": "Test Show", "year": 2005} if is_chosen else None
    assert _places(await proposed(db_session, [name], title=title)) == [place]


async def test_a_second_version_is_numbered_as_the_next_one(db_session):
    told = await proposed(db_session, [f"{SHOW} - 05v2 [1080p].mkv", f"{SHOW} - 06 [1080p].mkv"])
    assert [one.first for one in told.files] == [5, 6]


@pytest.mark.parametrize("name", [
    "[Team] Some Film - 2049 [1080p].mkv", "Some Film 2.mkv", "Some Film - 12.mkv", "Apollo 13 VOSTFR.mkv", "12 Films.mkv",
    "[Team] Some Film - The End [1080p].mkv", "Of 12 Men.mkv", "Some Film (1 of 2).avi", "Some.Film.3sur3.avi", "Some Film - 1 VOSTFR.mkv",
])
async def test_a_number_that_may_be_that_of_a_film_is_left_alone(name):
    assert read_numbered_so(name) is None


async def test_why_it_is_to_be_checked(db_session):
    told = await proposed(db_session, ["[Team] Test Show - 12 [1080p].mkv", "[Team] Test Show - 05v2 [1080p].mkv"])
    assert [one.why for one in told.files] == [Why.COUNTED_ON, Why.SEASON_GUESSED]


@pytest.mark.parametrize(("paths", "places"), [
    # Some sources give the file a name of their own, and leave the folder as it was.
    (["Test.Show.S02E05.1080p-TEAM/a8f3c29e.mkv"], [(2, 5, State.SURE)]),
    (["Downloads/Test.Show.S02E05E06.1080p-TEAM/a8f3c29e.mkv"], [(2, 5, State.SURE)]),
    (["Test.Show.S02E05.1080p-TEAM/Test Show.mkv"], [(2, 5, State.SURE)]),
    (["Test.Show.S02E05.1080p-TEAM/Test Show - Making of.mkv"], [(2, 1, State.CHECK)]),
    # What the folder of a whole season says is not of one file.
    (["Test.Show.S02E01-E09.1080p-TEAM/a8f3c29e.mkv"], [(2, 1, State.CHECK)]),
    # What the file says comes first, and two files are not one episode.
    (["Test.Show.S02E05.1080p-TEAM/test.show.s02e06.mkv"], [(2, 6, State.SURE)]),
    (["Test.Show.S02E05.1080p-TEAM/a8f3c29e.mkv", "Test.Show.S02E05.1080p-TEAM/b.mkv"], [(2, 1, State.CHECK), (2, 2, State.CHECK)]),
])
async def test_the_folder_of_one_episode_tells_it(db_session, paths, places):
    assert _places(await proposed(db_session, paths)) == places


@pytest.mark.parametrize(("name", "state"), [
    ("Intro.mkv", State.CHECK), ("Générique.mkv", State.CHECK), ("Making of.mkv", State.CHECK), ("Partie 2.mkv", State.CHECK), ("Action.mkv", State.SURE),
])
async def test_a_word_for_no_film_is_not_surely_the_film_of_that_name(db_session, fake_tmdb, name, state):  # noqa: F811
    fake_tmdb.films |= {n: (name, name, "2001-01-01") for n, name in enumerate(("Intro", "Générique", "Making of", "Partie 2"), start=20)}
    [told] = (await proposed(db_session, [name])).files
    assert told.state == state


@pytest.mark.parametrize(("name", "state"), [
    # Of another show, for sure, were it named after this one.
    ("The.Spectacle.S01E03.mkv", State.CHECK), ("Test.Show.Miami.S01E03.mkv", State.CHECK),
    # Of this one, as its folder says it in other words, and of nobody that TMDB knows.
    ("show.s01e03.mkv", State.SURE), ("Test.Show.2005.S01E03.mkv", State.SURE), ("tst-103.s01e03.mkv", State.SURE),
])
async def test_an_episode_of_another_show_is_not_surely_of_this_one(db_session, fake_tmdb, name, state):  # noqa: F811
    """Lost in the season of a show that lacks this very number, it was given its name, ticked."""
    fake_tmdb.series[7] = ("Test Show Miami", "Test Show Miami", "2009-01-01", {1: 9})
    [told] = (await proposed(db_session, [f"Test Show (2005)/Season 01/{name}"])).files
    assert (told.name, told.state) == ("Test Show - S01E03 - Part 1.3.mkv", state)
