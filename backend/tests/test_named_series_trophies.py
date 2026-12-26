"""From the history to the trophies: a series found by its name counts for who saw it whole, and for nobody else."""
import json

import pytest
from sqlalchemy import select

from models.portal.achievement import UserAchievement
from models.portal.series_outline import SeriesOutline
from services.library_languages import LIBRARY_LANGUAGES_SETTING
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.emby_index import ask_about_all_watched
from services.portal.trophy_rules import RULES, load_player
from services.settings import set_setting
from tests._named_series_helpers import (  # noqa: F401 -- fixtures among them
    SEA,
    WOOD,
    Watched,
    a_recalculation_awaited,
    as_sessions,
    tmdb_of_series,
    watch,
)
from tests._named_series_stories import STORIES
from tests._portal_profile_helpers import make_portal_user

pytestmark = pytest.mark.usefixtures("a_recalculation_awaited")
WHOLE, IN_A_DAY = "series_completed", "season_binge"
LONG = "The Very Long Name of a Test Series That Nobody Thought Would Ever Come to Its End"


async def _counted(db, watched: list[Watched]) -> dict[str, dict[str, int]]:
    """What each member gets from this history, once the loop has asked TMDB all it had to."""
    ids = {who: (await make_portal_user(db, username=who))[0].id for who in dict.fromkeys(play.who for play in watched)}
    db.add_all(as_sessions(watched))
    await db.commit()
    await ask_about_all_watched(db)
    counted = {}
    for who, user_id in ids.items():
        player = await load_player(db, user_id, RULES)
        counted[who] = {key: RULES[key].read(player).value for key in (WHOLE, IN_A_DAY, "original_languages", "decades_watched")}
    return counted


def _nothing_but(**counts: int) -> dict[str, int]:
    return {WHOLE: 0, IN_A_DAY: 0, "original_languages": 0, "decades_watched": 0, **counts}


ALL_OF_IT = _nothing_but(series_completed=1, season_binge=1, original_languages=1, decades_watched=1)


@pytest.mark.parametrize("name", STORIES)
async def test_nobody_finished_a_series_that_is_another_or_that_goes_on(db_session, tmdb_of_series, name):
    """Alice never did. What was linked to her tells the language and the year of a series she did watch."""
    story = STORIES[name]()
    tmdb_of_series.series = story.tmdb.series
    await set_setting(db_session, LIBRARY_LANGUAGES_SETTING, json.dumps({"shows": story.language}))
    seen = int("alice" in story.linked)
    assert (await _counted(db_session, story.watched))["alice"] == _nothing_but(original_languages=seen, decades_watched=seen)


@pytest.mark.parametrize("first_air_date", ["1974-01-01", ""], ids=["dated", "without a date"])
async def test_who_saw_it_whole_has_finished_it(db_session, tmdb_of_series, first_air_date):
    tmdb_of_series.add(7, "Test Series", SEA, first_air_date=first_air_date)
    counted = await _counted(db_session, [*watch("alice", SEA), *watch("bob", SEA[:9]), *watch("carol", WOOD, name="Nobody Knows It")])
    dated = int(bool(first_air_date))
    assert counted == {
        "alice": {**ALL_OF_IT, "decades_watched": dated}, "bob": _nothing_but(original_languages=1, decades_watched=dated), "carol": _nothing_but(),
    }


async def test_the_trophies_are_given_for_good(db_session, tmdb_of_series):
    tmdb_of_series.add(7, "Test Series", SEA)
    await seed_achievements(db_session)
    await _counted(db_session, watch("alice", SEA))
    await check_all_achievements(db_session, 1)
    given = set(await db_session.scalars(select(UserAchievement.achievement_id).where(UserAchievement.unlocked.is_(True))))
    assert {"completionist_1", "season_binge_1"} <= given


async def test_an_episode_more_than_tmdb_lists_is_asked_of_everybody(db_session, tmdb_of_series):
    """The titles say it is this series: whoever did not see that one has not finished it. Bob does not know there is one,
    in its season alone."""
    tmdb_of_series.add(7, "Test Series", SEA[:5], WOOD)
    counted = await _counted(db_session, [
        *watch("alice", SEA[:5]), *watch("alice", [*WOOD, "The Epilogue"], season=2, days_ago=250),
        *watch("bob", SEA[:5], days_ago=200), *watch("bob", WOOD, season=2, days_ago=150),
    ])
    assert (counted["alice"][WHOLE], counted["bob"][WHOLE]) == (1, 0)
    assert (counted["alice"][IN_A_DAY], counted["bob"][IN_A_DAY]) == (2, 1)
    assert await db_session.scalar(select(SeriesOutline.seasons)) == {"1": list(range(1, 6)), "2": list(range(1, 12))}


async def test_a_season_tmdb_does_not_list_leaves_nobody_told(db_session, tmdb_of_series):
    """The library numbered them otherwise."""
    tmdb_of_series.add(7, "Test Series", SEA)
    counted = await _counted(db_session, [*watch("alice", SEA), *watch("bob", [*SEA[:3]]), *watch("bob", WOOD[:3], season=2)])
    assert (counted["alice"][WHOLE], counted["alice"][IN_A_DAY]) == (0, 0)


@pytest.mark.parametrize(("name", "then"), [("Test Series", "La Série d'Essai"), (LONG, f"{LONG} (2021)")], ids=["translated", "long, a year added"])
async def test_two_names_of_one_series_make_one(db_session, tmdb_of_series, name, then):
    """It was renamed between two seasons."""
    tmdb_of_series.add(7, {"fr": "La Série d'Essai", "en": name}, SEA, WOOD, original_name=name)
    watched = [*watch("alice", SEA, name=name), *watch("alice", WOOD, name=then, season=2, days_ago=200)]
    assert (await _counted(db_session, watched))["alice"] == {**ALL_OF_IT, IN_A_DAY: 2}


async def test_what_is_imported_later_makes_the_list_longer(db_session, tmdb_of_series):
    """Alice had finished it as far as anybody knew. Bob's history brings an episode she never saw."""
    tmdb_of_series.add(7, "Test Series", SEA)
    assert (await _counted(db_session, watch("alice", SEA)))["alice"][WHOLE] == 1
    await _counted(db_session, watch("bob", [*SEA, "The Epilogue"], days_ago=200))
    player = await load_player(db_session, 1, [WHOLE])
    assert RULES[WHOLE].read(player).value == 0
