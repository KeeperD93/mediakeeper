"""The four dated secrets nothing ever checked: Halloween, Valentine, Easter, Christmas.

Their ``condition_type`` was declared and listed as implemented, yet no pass read
it, so no player could unlock them. These tests run the whole chain —
catalogue, pass, routing — rather than the rule alone: a rule that works while
nothing calls it is exactly the state these trophies were in.
"""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.achievements_seasonal import SEASONAL_IDS
from tests._portal_profile_helpers import make_portal_user

# Noon keeps every case on the same calendar day: with no zone saved, the
# instance counts days in UTC.
HALLOWEEN = datetime(2026, 10, 31, 12, tzinfo=UTC)
VALENTINE = datetime(2026, 2, 14, 12, tzinfo=UTC)
EASTER = datetime(2026, 4, 5, 12, tzinfo=UTC)  # Easter Sunday 2026
CHRISTMAS = datetime(2026, 12, 25, 12, tzinfo=UTC)


def _play(
    db,
    *,
    emby_id: str,
    started: datetime,
    genres: str | None = None,
    item_name: str = "Test Movie",
    item_type: str = "Movie",
    finished: bool = True,
) -> None:
    """One two-hour play for that player."""
    key = f"sess-{started:%Y%m%d}-{item_name}"
    db.add(PlaybackSession(
        session_key=key, user_id=emby_id, user_name="Alice", item_id=f"item-{key}",
        item_name=item_name, item_type=item_type, library_name="Movies",
        genres=genres, started_at=started, last_seen_at=started + timedelta(hours=2),
        ended_at=started + timedelta(hours=2), completed_at=started + timedelta(hours=2) if finished else None,
        is_active=False, measured=True,
        watched_seconds=7200, exclusive_seconds=7200,
    ))


async def _unlocked(db, user_id: int, achievement_id: str) -> bool:
    row = (await db.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == user_id,
            UserAchievement.achievement_id == achievement_id,
        )
    )).scalar_one_or_none()
    return bool(row and row.unlocked)


@pytest.mark.parametrize(
    ("achievement_id", "started", "genres", "item_name"),
    [
        ("secret_halloween", HALLOWEEN, "Horror", "Test Movie"),
        ("secret_valentine", VALENTINE, "Romance", "Test Movie"),
        ("secret_easter", EASTER, "Family", "Test Movie"),
        ("secret_christmas", CHRISTMAS, "Comedy", "A Test Christmas"),
    ],
)
@pytest.mark.asyncio
async def test_a_dated_secret_unlocks_on_the_play_it_promises(
    db_session, achievement_id, started, genres, item_name,
):
    alice, _ = await make_portal_user(db_session, username="Alice")
    await seed_achievements(db_session)
    _play(db_session, emby_id="emby-Alice", started=started,
          genres=genres, item_name=item_name)
    await db_session.commit()

    unlocks = await check_all_achievements(db_session, alice.id)

    assert achievement_id in {unlock["achievement_id"] for unlock in unlocks}
    assert await _unlocked(db_session, alice.id, achievement_id)


@pytest.mark.parametrize(
    ("achievement_id", "started", "genres", "item_name"),
    [
        # Right day, wrong genre.
        ("secret_halloween", HALLOWEEN, "Comedy", "Test Movie"),
        ("secret_valentine", VALENTINE, "Horror", "Test Movie"),
        ("secret_easter", EASTER, "Horror", "Test Movie"),
        # Right month, a title that names nothing.
        ("secret_christmas", CHRISTMAS, "Comedy", "Test Movie"),
    ],
)
@pytest.mark.asyncio
async def test_a_dated_secret_stays_locked_without_what_it_asks(
    db_session, achievement_id, started, genres, item_name,
):
    alice, _ = await make_portal_user(db_session, username="Alice")
    await seed_achievements(db_session)
    _play(db_session, emby_id="emby-Alice", started=started,
          genres=genres, item_name=item_name)
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)

    assert not await _unlocked(db_session, alice.id, achievement_id)


@pytest.mark.asyncio
async def test_a_festive_movie_given_up_unlocks_nothing(db_session):
    alice, _ = await make_portal_user(db_session, username="Alice")
    await seed_achievements(db_session)
    for started, genres in ((HALLOWEEN, "Horror"), (VALENTINE, "Romance"), (EASTER, "Family"), (CHRISTMAS, None)):
        _play(db_session, emby_id="emby-Alice", started=started, genres=genres,
              item_name="A Test Christmas", finished=False)
    await db_session.commit()

    unlocks = await check_all_achievements(db_session, alice.id)

    assert "secret_first_play" in {unlock["achievement_id"] for unlock in unlocks}
    assert {unlock["achievement_id"] for unlock in unlocks}.isdisjoint(SEASONAL_IDS)


@pytest.mark.asyncio
async def test_the_plays_already_recorded_count(db_session):
    """The pass rereads the whole history, so a past Halloween pays off at once."""
    alice, _ = await make_portal_user(db_session, username="Alice")
    await seed_achievements(db_session)
    _play(db_session, emby_id="emby-Alice", started=HALLOWEEN - timedelta(days=365),
          genres="Horreur", item_name="Test Movie")
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)

    assert await _unlocked(db_session, alice.id, "secret_halloween")
