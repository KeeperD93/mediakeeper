"""Two live profiles on one Emby account: each earns on their own plays, and each
counts as somebody else.

A rename on the media server followed by the "Sync Emby IDs" of older versions left two
MediaKeeper profiles holding the same ``emby_user_id``. ``played_by`` tells their rows
apart by the name the row carries, and these tests pin both sides of that line:

* the hours of the neighbour never count toward the observed player's own trophies
  (the all-nighter, the no-life, the correction tool),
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
from services.portal.playback_owner import played_by
from services.portal.trophy_rules import load_others
from services.portal.zone_correction._context import AchievementInfo
from services.portal.zone_correction._plan import _player
from tests._portal_profile_helpers import make_portal_user

SHARED_ID = "emby-bob"
NEW_YEAR = datetime(2025, 12, 31, 22, tzinfo=UTC)
IN_UTC = type("Ctx", (), {"zone": UTC})()
ALL_NIGHTER = AchievementInfo("secret_allnight", "secret_allnight", 1, "")


def _play(
    db,
    name: str,
    key: str,
    started: datetime,
    hours: float = 2,
    item_id: str = "item-1",
    emby_id: str = SHARED_ID,
) -> None:
    seconds = int(hours * 3600)
    db.add(PlaybackSession(
        session_key=key, measured=True, watched_seconds=seconds, exclusive_seconds=seconds, user_id=emby_id, user_name=name, item_id=item_id,
        item_name="Test Movie", item_type="Movie", library_name="Movies",
        started_at=started, last_seen_at=started + timedelta(hours=hours),
        ended_at=started + timedelta(hours=hours), completed_at=started + timedelta(hours=hours), is_active=False,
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
    """Carl finished the new title an hour before Bob: the pilot seat is Carl's."""
    bob, carl = await _sharing_profiles(db_session)
    await seed_achievements(db_session)
    added = datetime(2026, 2, 1, 12, tzinfo=UTC)
    db_session.add(EmbyTmdbIndex(
        emby_item_id="item-fresh", tmdb_id=12345, media_type=TMDB_MEDIA_MOVIE, title="Test Movie",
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
async def test_the_neighbour_of_a_shared_id_counts_for_the_guard(db_session):
    """Nobody else has played until Carl does, though both profiles hold the same id."""
    bob, _ = await _sharing_profiles(db_session)
    bob_rows = played_by(PlaybackSession, SHARED_ID, "Bob")
    _play(db_session, "Bob", "bob-only", NEW_YEAR)
    await db_session.commit()
    assert (await load_others(db_session, bob_rows, [])).plays == []

    _play(db_session, "Carl", "carl-too", NEW_YEAR + timedelta(days=1))
    await db_session.commit()
    assert [play.started_at for play in (await load_others(db_session, bob_rows, [])).plays] == [NEW_YEAR + timedelta(days=1)]


@pytest.mark.asyncio
async def test_one_human_on_two_emby_ids_is_still_alone(db_session):
    """A reinstalled media server leaves an old id behind; it is not a second person.

    The guard is what keeps the lonely new year off a single-human instance, so an old
    id of her own must not pass for somebody else.
    """
    alice, _ = await make_portal_user(db_session, username="Alice", emby_user_id="emby-new")
    await seed_achievements(db_session)
    _play(db_session, "Alice", "under-the-new-id", NEW_YEAR, emby_id="emby-new")
    _play(db_session, "Alice", "under-the-old-id", NEW_YEAR + timedelta(minutes=10),
          emby_id="emby-of-the-old-server", item_id="item-2")
    await db_session.commit()

    alice_rows = played_by(PlaybackSession, "emby-new", "Alice")
    assert (await load_others(db_session, alice_rows, [])).plays == []

    await check_all_achievements(db_session, alice.id)
    assert not await _unlocked(db_session, alice.id, "secret_lonely")


@pytest.mark.asyncio
async def test_the_correction_tool_reads_only_the_player_own_spans(db_session):
    """The hour trophies it re-judges rest on the same rows the pass reads."""
    bob, _ = await _sharing_profiles(db_session)
    _play(db_session, "Bob", "bob-span", NEW_YEAR, hours=3)
    _play(db_session, "Carl", "carl-span", NEW_YEAR + timedelta(days=1), hours=8)
    await db_session.commit()

    plays = await _player(db_session, IN_UTC, bob.id, [ALL_NIGHTER])

    assert [(play.started_at, play.ended_at) for play in plays.plays] == [
        (NEW_YEAR, NEW_YEAR + timedelta(hours=3)),
    ]
