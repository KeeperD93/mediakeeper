"""The extras of a film or of a show: told from the titles, and left under their name."""
import pytest

from constants.media_names import State, Why
from tests._names_bench import fake_tmdb, proposed  # noqa: F401 -- a fixture

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("fake_tmdb")]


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


@pytest.mark.parametrize("ending", ["interview", "scene", "short", "deleted", "other", "trailer"])
async def test_beside_its_film_an_extra_is_told_by_the_end_of_its_name(db_session, ending):
    """Taken for another copy of the film, it would get its name, and be ticked."""
    film, extra = "Test Movie (2019)/Test Movie (2019).mkv", f"Test Movie (2019)/Test Movie (2019)-{ending}.mp4"
    told = await proposed(db_session, [film, extra])
    assert [(one.state, one.why) for one in told.files] == [(State.DONE, None), (State.UNKNOWN, Why.BONUS)]
    # The film may not be in the selection.
    there = {"Test Movie (2019)": ["Test Movie (2019).mkv", f"Test Movie (2019)-{ending}.mp4"]}
    assert (await proposed(db_session, [extra], there=there)).files[0].why is Why.BONUS
