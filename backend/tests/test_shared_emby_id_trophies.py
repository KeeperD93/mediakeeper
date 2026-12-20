"""Two live profiles on one Emby account: each earns on their own plays, and each
counts as somebody else.

A rename on the media server followed by "Sync Emby IDs" can leave two MediaKeeper
profiles holding the same ``emby_user_id``. ``played_by`` then tells their rows apart
by the name the row carries, and these tests pin both sides of that line:

* the hours of the neighbour never count toward the observed player's own trophies
  (the all-nighter, the no-life, the king of the month, the correction tool),
* the neighbour is another player for the trophies that need one (watching along,
  the first viewer), and breaks the solitude of the one that needs nobody.
"""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from constants.tmdb_media import TMDB_MEDIA_MOVIE
from models.playback_stats import PlaybackSession
from models.portal.achievement import UserAchievement
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.achievements import check_all_achievements, seed_achievements
from services.portal.playback_king import king_month_leaders, king_monthly_totals
from services.portal.playback_overlap import has_distinct_player_universe
from services.portal.playback_owner import shared_emby_ids
from services.portal.zone_correction._plan import _player_plays
from tests._portal_profile_helpers import make_portal_user

SHARED_ID = "emby-bob"
NEW_YEAR = datetime(2025, 12, 31, 22, tzinfo=UTC)
NO_EXCLUSION = type("Ctx", (), {"excl_filters": []})()


def _play(
    db,
    name: str,
    key: str,
    started: datetime,
    hours: float = 2,
    item_id: str = "item-1",
    emby_id: str = SHARED_ID,
) -> None:
    db.add(PlaybackSession(
        session_key=key, user_id=emby_id, user_name=name, item_id=item_id,
        item_name="Test Movie", item_type="Movie", library_name="Movies",
        started_at=started, last_seen_at=started + timedelta(hours=hours),
        ended_at=started + timedelta(hours=hours), is_active=False,
    ))


async def _sharing_profiles(db):
    """Bob, renamed on Emby, and Carl, whose profile the id sync put on his account."""
    bob, _ = await make_portal_user(db, username="Bob", emby_user_id=SHARED_ID)
    carl, _ = await make_portal_user(db, username="Carl", emby_user_id=SHARED_ID)
    return bob, carl


async def _unlocked(db, user_id: int, ach_id: str) -> bool:
    row = (await db.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == user_id,
            UserAchievement.achievement_id == ach_id,
        )
    )).scalar_one_or_none()
    return bool(row and row.unlocked)


@pytest.mark.asyncio
async def test_the_all_nighter_ignores_the_hours_of_the_neighbour(db_session):
    """Carl watches 22:00 to 06:00; Bob, 12 minutes. Neither night is Bob's."""
    bob, carl = await _sharing_profiles(db_session)
    await seed_achievements(db_session)
    _play(db_session, "Carl", "carl-all-night", NEW_YEAR, hours=8)
    _play(db_session, "Bob", "bob-short", NEW_YEAR + timedelta(days=2), hours=0.2)
    await db_session.commit()

    await check_all_achievements(db_session, bob.id)
    await check_all_achievements(db_session, carl.id)

    assert not await _unlocked(db_session, bob.id, "secret_allnight")
    assert await _unlocked(db_session, carl.id, "secret_allnight")


@pytest.mark.asyncio
async def test_the_no_life_ignores_the_hours_of_the_neighbour(db_session):
    """24 hours watched in 48, all of them Carl's: Bob keeps his own count."""
    bob, carl = await _sharing_profiles(db_session)
    await seed_achievements(db_session)
    base = datetime(2026, 3, 1, 8, tzinfo=UTC)
    for hour in range(24):
        _play(
            db_session, "Carl", f"carl-{hour}", base + timedelta(hours=hour),
            hours=1, item_id=f"item-{hour}",
        )
    _play(db_session, "Bob", "bob-one", base, hours=1, item_id="item-bob")
    await db_session.commit()

    await check_all_achievements(db_session, bob.id)
    await check_all_achievements(db_session, carl.id)

    assert not await _unlocked(db_session, bob.id, "secret_no_life")
    assert await _unlocked(db_session, carl.id, "secret_no_life")


@pytest.mark.asyncio
async def test_the_neighbour_is_another_player_to_watch_along_with(db_session):
    """Same title, same hour, one Emby account, two players: both are in sync."""
    bob, carl = await _sharing_profiles(db_session)
    await seed_achievements(db_session)
    _play(db_session, "Bob", "bob-watch", NEW_YEAR)
    _play(db_session, "Carl", "carl-watch", NEW_YEAR + timedelta(minutes=30))
    await db_session.commit()

    await check_all_achievements(db_session, bob.id)

    assert await _unlocked(db_session, bob.id, "secret_sync")


@pytest.mark.asyncio
async def test_the_neighbour_breaks_the_solitude_of_the_new_year(db_session):
    """Somebody else was watching on the same account: Bob was not alone."""
    bob, _ = await _sharing_profiles(db_session)
    await seed_achievements(db_session)
    _play(db_session, "Bob", "bob-nye", NEW_YEAR)
    _play(db_session, "Carl", "carl-nye", NEW_YEAR + timedelta(minutes=10), item_id="item-2")
    await db_session.commit()

    await check_all_achievements(db_session, bob.id)

    assert not await _unlocked(db_session, bob.id, "secret_lonely")


@pytest.mark.asyncio
async def test_the_neighbour_can_have_opened_the_fresh_title_first(db_session):
    """Carl opened the new title an hour before Bob: the pilot seat is Carl's."""
    bob, carl = await _sharing_profiles(db_session)
    await seed_achievements(db_session)
    added = datetime(2026, 2, 1, 12, tzinfo=UTC)
    db_session.add(EmbyTmdbIndex(
        emby_item_id="item-fresh", tmdb_id=12345, media_type=TMDB_MEDIA_MOVIE,
        date_created=added,
    ))
    _play(db_session, "Carl", "carl-first", added + timedelta(hours=1), item_id="item-fresh")
    _play(db_session, "Bob", "bob-second", added + timedelta(hours=2), item_id="item-fresh")
    await db_session.commit()

    await check_all_achievements(db_session, bob.id)
    await check_all_achievements(db_session, carl.id)

    assert not await _unlocked(db_session, bob.id, "secret_pilot")
    assert await _unlocked(db_session, carl.id, "secret_pilot")


@pytest.mark.asyncio
async def test_the_month_ranks_each_player_of_a_shared_id_apart(db_session):
    """Carl's four hours and Bob's one are two totals, and Carl wins the month."""
    await _sharing_profiles(db_session)
    _play(db_session, "Carl", "carl-month", datetime(2026, 5, 2, 20, tzinfo=UTC), hours=4)
    _play(db_session, "Bob", "bob-month", datetime(2026, 5, 3, 20, tzinfo=UTC), hours=1)
    await db_session.commit()

    shared = await shared_emby_ids(db_session)
    rows = (await db_session.execute(select(
        PlaybackSession.user_id, PlaybackSession.user_name,
        PlaybackSession.started_at, PlaybackSession.ended_at,
    ))).all()
    totals = king_monthly_totals(
        ((uid, name.lower(), start, end) for uid, name, start, end in rows), UTC, shared,
    )

    assert totals[(2026, 5)] == {(SHARED_ID, "carl"): 4 * 3600.0, (SHARED_ID, "bob"): 3600.0}
    assert king_month_leaders(totals)[(2026, 5)] == (SHARED_ID, "carl")


@pytest.mark.asyncio
async def test_two_profiles_on_one_id_are_two_players(db_session):
    """The anti-trivial guard counts players, so a shared account holds two."""
    await _sharing_profiles(db_session)
    _play(db_session, "Bob", "bob-only", NEW_YEAR)
    await db_session.commit()
    assert not await has_distinct_player_universe(db_session)

    _play(db_session, "Carl", "carl-too", NEW_YEAR + timedelta(days=1))
    await db_session.commit()
    assert await has_distinct_player_universe(db_session)


@pytest.mark.asyncio
async def test_a_renamed_player_alone_on_their_id_stays_one_player(db_session):
    """Two names, one live profile: the guard still sees a single-player instance."""
    await make_portal_user(db_session, username="Bob", emby_user_id=SHARED_ID)
    _play(db_session, "Bob", "bob-new-name", NEW_YEAR)
    _play(db_session, "Robert", "bob-old-name", NEW_YEAR + timedelta(days=1))
    await db_session.commit()

    assert not await has_distinct_player_universe(db_session)


@pytest.mark.asyncio
async def test_the_correction_tool_reads_only_the_player_own_spans(db_session):
    """The hour trophies it re-judges rest on the same rows the pass reads."""
    bob, _ = await _sharing_profiles(db_session)
    _play(db_session, "Bob", "bob-span", NEW_YEAR, hours=3)
    _play(db_session, "Carl", "carl-span", NEW_YEAR + timedelta(days=1), hours=8)
    await db_session.commit()

    plays = await _player_plays(db_session, NO_EXCLUSION, bob.id)

    assert plays.keys == {(SHARED_ID, "bob")}
    assert plays.spans == [(NEW_YEAR, NEW_YEAR + timedelta(hours=3))]
