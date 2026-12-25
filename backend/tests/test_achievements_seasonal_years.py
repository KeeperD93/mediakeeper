"""The year badges of the dated secrets say the same thing as the trophies.

They used to be computed by queries of their own, which read the day in the
zone of the database and skipped the genre and the movie the rules ask for. A
badge could therefore name a year the trophy was never earned on, and miss the
year it was. These tests pin both ends on the hours where the two readings
disagree: around local midnight, where a Paris day and a UTC day part ways.
"""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from models.playback_stats import PlaybackSession
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.achievements_seasonal import (
    SEASONAL_COLUMNS,
    SEASONAL_IDS,
    SeasonalPlay,
    _compute_seasonal_years,
)
from services.portal.trophy_rules import RULES, Player, Title
from services.settings import set_setting
from tests._portal_profile_helpers import make_portal_user
from tests._trophy_history_helpers import TICKS

# 23:30 UTC on Thursday the 12th is 00:30 on Friday the 13th in Paris.
EVE_OF_FRIDAY_13 = datetime(2026, 2, 12, 23, 30, tzinfo=UTC)
# 23:30 UTC on Friday the 13th is 00:30 on Saturday the 14th in Paris.
END_OF_FRIDAY_13 = datetime(2026, 2, 13, 23, 30, tzinfo=UTC)


def _play(db, *, started: datetime, genres: str | None = None,
          item_name: str = "Test Movie", item_type: str = "Movie", finished: bool = True) -> None:
    key = f"sess-{started:%Y%m%d%H%M}-{item_name}"
    db.add(PlaybackSession(
        session_key=key, user_id="emby-Alice", user_name="Alice",
        item_id=f"item-{key}", item_name=item_name, item_type=item_type,
        library_name="Movies", genres=genres, started_at=started,
        last_seen_at=started + timedelta(hours=2), ended_at=started + timedelta(hours=2),
        completed_at=started + timedelta(hours=2) if finished else None,
        is_active=False, measured=True, watched_seconds=7200, exclusive_seconds=7200,
    ))


async def _years(db, user_id: int, achievement_id: str) -> list[int]:
    return (await _compute_seasonal_years(db, user_id)).get(achievement_id, [])


@pytest.fixture
async def alice_in_paris(db_session):
    """A player on an instance whose day starts in Paris."""
    alice, _ = await make_portal_user(db_session, username="Alice")
    await set_setting(db_session, INSTANCE_TIMEZONE_KEY, "Europe/Paris")
    await seed_achievements(db_session)
    return alice


@pytest.mark.asyncio
async def test_a_badge_follows_the_local_day_not_the_stored_one(db_session, alice_in_paris):
    """Watched at 00:30 Paris on Friday the 13th: the badge belongs to that year."""
    _play(db_session, started=EVE_OF_FRIDAY_13, genres="Horror")
    await db_session.commit()

    assert await _years(db_session, alice_in_paris.id, "secret_friday13") == [2026]


@pytest.mark.asyncio
async def test_no_badge_for_a_play_that_fell_on_the_next_local_day(
    db_session, alice_in_paris,
):
    """Watched at 00:30 Paris on Saturday: no Friday the 13th, so no badge."""
    _play(db_session, started=END_OF_FRIDAY_13, genres="Horror")
    await db_session.commit()

    assert await _years(db_session, alice_in_paris.id, "secret_friday13") == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("achievement_id", "started", "genres"),
    [
        ("secret_friday13", datetime(2026, 2, 13, 12, tzinfo=UTC), "Comedy"),
        ("secret_summer", datetime(2026, 7, 15, 12, tzinfo=UTC), "Comedy"),
        ("secret_halloween", datetime(2026, 10, 31, 12, tzinfo=UTC), "Comedy"),
        ("secret_valentine", datetime(2026, 2, 14, 12, tzinfo=UTC), "Horror"),
        ("secret_easter", datetime(2026, 4, 5, 12, tzinfo=UTC), "Horror"),
    ],
)
async def test_no_badge_on_the_right_day_with_the_wrong_genre(
    db_session, alice_in_paris, achievement_id, started, genres,
):
    """The badge asks what the trophy asks, genre included."""
    _play(db_session, started=started, genres=genres)
    await db_session.commit()

    assert await _years(db_session, alice_in_paris.id, achievement_id) == []


@pytest.mark.asyncio
async def test_no_badge_for_an_episode_of_the_right_genre(db_session, alice_in_paris):
    """"Watch a horror movie" means a movie, for the badge as for the trophy."""
    _play(db_session, started=EVE_OF_FRIDAY_13, genres="Horror", item_type="Episode")
    await db_session.commit()

    assert await _years(db_session, alice_in_paris.id, "secret_friday13") == []


@pytest.mark.asyncio
async def test_the_badge_and_the_trophy_agree_on_the_same_history(
    db_session, alice_in_paris,
):
    """The point of reading one rule: both answers come from the same place."""
    _play(db_session, started=EVE_OF_FRIDAY_13, genres="Horror")
    await db_session.commit()

    unlocks = await check_all_achievements(db_session, alice_in_paris.id)

    assert "secret_friday13" in {unlock["achievement_id"] for unlock in unlocks}
    assert await _years(db_session, alice_in_paris.id, "secret_friday13") == [2026]


@pytest.mark.asyncio
async def test_each_dated_secret_gets_the_year_of_its_own_rule(
    db_session, alice_in_paris,
):
    """One history, four festive days of two different years, each badge its own."""
    _play(db_session, started=datetime(2026, 10, 31, 12, tzinfo=UTC), genres="Horror")
    _play(db_session, started=datetime(2027, 2, 14, 12, tzinfo=UTC), genres="Romance")
    _play(db_session, started=datetime(2026, 4, 5, 12, tzinfo=UTC), genres="Family")
    _play(db_session, started=datetime(2027, 12, 15, 12, tzinfo=UTC),
          genres="Comedy", item_name="A Test Christmas")
    await db_session.commit()

    years = await _compute_seasonal_years(db_session, alice_in_paris.id)

    assert years["secret_halloween"] == [2026]
    assert years["secret_valentine"] == [2027]
    assert years["secret_easter"] == [2026]
    assert years["secret_christmas"] == [2027]
    assert years["secret_friday13"] == []


# The day each rule says yes to, so it reads a play to the end instead of
# stopping at the date: a rule asked on the wrong day touches no column at all.
TRIGGERING_DAY = {
    "secret_christmas": datetime(2026, 12, 15, 12, tzinfo=UTC),
    "secret_halloween": datetime(2026, 10, 31, 12, tzinfo=UTC),
    "secret_valentine": datetime(2026, 2, 14, 12, tzinfo=UTC),
    "secret_easter": datetime(2026, 4, 5, 12, tzinfo=UTC),
    "secret_newyear": datetime(2026, 1, 1, tzinfo=UTC),
    "secret_summer": datetime(2026, 7, 15, 12, tzinfo=UTC),
    "secret_friday13": datetime(2026, 2, 13, 12, tzinfo=UTC),
}


GENRES = {
    "secret_christmas": None, "secret_newyear": None, "secret_halloween": "Horror", "secret_friday13": "Horror",
    "secret_valentine": "Romance", "secret_easter": "Family", "secret_summer": "Adventure",
}


@pytest.mark.parametrize("named", [True, False])
@pytest.mark.parametrize("achievement_id", SEASONAL_IDS)
def test_a_seasonal_rule_reads_no_column_beyond_the_ones_loaded(achievement_id, named):
    """The badges load a few columns, not whole rows, to keep the profile quick.

    A rule that comes to need another would raise on a real profile, where only
    these are there. Here it raises in CI instead, naming the attribute.
    Each rule is asked on a day it answers to, so it reaches the columns, of a movie the play says
    enough of, then of one only its title tells about.
    """
    only_for_finished_at = {"session_key", "runtime_ticks", "watched_seconds"}
    asked = {column.key for column in SEASONAL_COLUMNS} - only_for_finished_at
    # How long the title lasts is told by either column.
    assert asked - {"duration_ticks"} | {"length_ticks", "local_start"} == set(SeasonalPlay._fields)
    day = TRIGGERING_DAY[achievement_id]
    play = SeasonalPlay(
        started_at=day, ended_at=day, completed_at=day, local_start=day, item_id="film-1", item_type="Movie",
        genres=GENRES[achievement_id] if named else "ホラー", item_name="A Test Christmas" if named else "テスト",
        length_ticks=None,
    )
    title = Title(
        2001, "en", day, None, removed=True, name=play.item_name,
        genre_ids=[] if named else [12, 27, 10749, 10751], christmas=not named,
    )

    assert RULES[achievement_id].read(Player(now=day, zone=UTC, plays=[play], titles={"film-1": title})).value == 1


@pytest.mark.asyncio
async def test_no_badge_for_a_movie_given_up(db_session, alice_in_paris):
    _play(db_session, started=EVE_OF_FRIDAY_13, genres="Horror", finished=False)
    await db_session.commit()

    assert await _years(db_session, alice_in_paris.id, "secret_friday13") == []


@pytest.mark.asyncio
async def test_an_imported_movie_gets_its_badge_once_its_length_is_known(db_session, alice_in_paris):
    _play(db_session, started=EVE_OF_FRIDAY_13, genres="Horror", finished=False)
    await db_session.execute(update(PlaybackSession).values(session_key="js_1"))
    await db_session.commit()
    assert await _years(db_session, alice_in_paris.id, "secret_friday13") == []

    await db_session.execute(update(PlaybackSession).values(runtime_ticks=7200 * TICKS))
    await db_session.commit()
    assert await _years(db_session, alice_in_paris.id, "secret_friday13") == [2026]


@pytest.mark.asyncio
async def test_the_badge_of_the_new_year_is_the_year_that_begins(db_session, alice_in_paris):
    """Started on December 31, 2025 at 23:00 in Paris: the year celebrated is 2026."""
    _play(db_session, started=datetime(2025, 12, 31, 22, tzinfo=UTC))
    await db_session.commit()

    unlocks = await check_all_achievements(db_session, alice_in_paris.id)

    assert "secret_newyear" in {unlock["achievement_id"] for unlock in unlocks}
    assert await _years(db_session, alice_in_paris.id, "secret_newyear") == [2026]


@pytest.mark.asyncio
async def test_a_badge_lists_every_year_the_rule_was_met(db_session, alice_in_paris):
    """Two Halloweens, two years, in order."""
    _play(db_session, started=datetime(2025, 10, 31, 20, tzinfo=UTC), genres="Horror")
    _play(db_session, started=datetime(2026, 10, 31, 20, tzinfo=UTC), genres="Horreur")
    await db_session.commit()

    assert await _years(db_session, alice_in_paris.id, "secret_halloween") == [2025, 2026]
