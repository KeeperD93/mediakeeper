"""The bathroom break trophy, on the pauses the collector recorded."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from core.security import hash_password
from models.playback_stats import PlaybackPauseEvent
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.user import User
from services.portal.achievements import check_all_achievements, seed_achievements
from services.settings import set_setting


async def _make_viewer(db, username: str) -> User:
    user = User(
        username=username,
        hashed_password=hash_password("ViewerPassword123!"),
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    db.add(UserProfile(
        user_id=user.id,
        display_name=username,
        role="viewer",
        account_active=True,
        emby_user_id="EMBY-PIPI",
    ))
    await db.commit()
    return user


def _qualifying_event(*, user_name: str, idx: int, item_name: str,
                      base: datetime) -> PlaybackPauseEvent:
    pause_started = base + timedelta(hours=idx)
    return PlaybackPauseEvent(
        session_key=f"EMBY-PIPI_MOVIE-{idx}_SESSION-{idx}",
        emby_session_id=f"SESSION-{idx}",
        user_id="EMBY-PIPI",
        user_name=user_name,
        item_id=f"MOVIE-{idx}",
        item_name=item_name,
        item_type="Movie",
        pause_started_at=pause_started,
        resumed_at=pause_started + timedelta(seconds=180),
        duration_seconds=180,
    )


async def _is_unlocked(db, user_id: int, ach_id: str) -> bool:
    row = (await db.execute(
        select(UserAchievement).where(
            UserAchievement.user_id == user_id,
            UserAchievement.achievement_id == ach_id,
        )
    )).scalar_one_or_none()
    return bool(row and row.unlocked)


@pytest.mark.asyncio
async def test_secret_pipi_unlocks_with_5_qualifying_pause_events(db_session):
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    base = datetime(2026, 5, 6, 20, 0, tzinfo=timezone.utc)
    for i in range(5):
        db_session.add(_qualifying_event(
            user_name=alice.username, idx=i, item_name=f"Movie {i}", base=base,
        ))
    await db_session.commit()

    unlocks = await check_all_achievements(db_session, alice.id)
    unlock_ids = {u.get("achievement_id") or u.get("id") for u in unlocks}
    assert "secret_pipi" in unlock_ids
    assert await _is_unlocked(db_session, alice.id, "secret_pipi")


@pytest.mark.asyncio
async def test_secret_pipi_does_not_unlock_with_4_qualifying_events(db_session):
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    base = datetime(2026, 5, 6, 20, 0, tzinfo=timezone.utc)
    for i in range(4):
        db_session.add(_qualifying_event(
            user_name=alice.username, idx=i, item_name=f"Movie {i}", base=base,
        ))
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await _is_unlocked(db_session, alice.id, "secret_pipi")


@pytest.mark.asyncio
async def test_secret_pipi_ignores_open_and_out_of_range_events(db_session):
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    base = datetime(2026, 5, 6, 20, 0, tzinfo=timezone.utc)
    # 3 qualifying (180s) + 2 open + 2 too short (60s) + 2 too long (600s).
    payloads = [180, 180, 180, None, None, 60, 60, 600, 600]
    for i, duration in enumerate(payloads):
        pause_started = base + timedelta(hours=i)
        if duration is None:
            resumed_at = None
        else:
            resumed_at = pause_started + timedelta(seconds=duration)
        db_session.add(PlaybackPauseEvent(
            session_key=f"EMBY-PIPI_MOVIE-{i}_SESSION-{i}",
            user_id="EMBY-PIPI",
            user_name=alice.username,
            item_id=f"MOVIE-{i}",
            item_name=f"Movie {i}",
            item_type="Movie",
            pause_started_at=pause_started,
            resumed_at=resumed_at,
            duration_seconds=duration,
        ))
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await _is_unlocked(db_session, alice.id, "secret_pipi")


@pytest.mark.asyncio
async def test_secret_pipi_skips_excluded_item_name(db_session):
    """5 qualifying pauses on an item blacklisted via stats.exclusions
    must NOT unlock the trophy."""
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)
    await set_setting(
        db_session, "stats.exclusions",
        json.dumps([{"mode": "exact", "value": "Excluded Theme"}]),
    )

    base = datetime(2026, 5, 6, 20, 0, tzinfo=timezone.utc)
    for i in range(5):
        db_session.add(_qualifying_event(
            user_name=alice.username, idx=i,
            item_name="Excluded Theme", base=base,
        ))
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await _is_unlocked(db_session, alice.id, "secret_pipi")


@pytest.mark.asyncio
async def test_secret_pipi_mixed_exclusion_below_threshold_no_unlock(db_session):
    """4 qualifying non-excluded events + 1 excluded event = below
    threshold; the excluded one is filtered out."""
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)
    await set_setting(
        db_session, "stats.exclusions",
        json.dumps([{"mode": "exact", "value": "Excluded Theme"}]),
    )

    base = datetime(2026, 5, 6, 20, 0, tzinfo=timezone.utc)
    for i in range(4):
        db_session.add(_qualifying_event(
            user_name=alice.username, idx=i,
            item_name=f"Movie {i}", base=base,
        ))
    db_session.add(_qualifying_event(
        user_name=alice.username, idx=99,
        item_name="Excluded Theme", base=base,
    ))
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await _is_unlocked(db_session, alice.id, "secret_pipi")


@pytest.mark.asyncio
async def test_secret_pipi_unlocks_with_5_non_excluded_events_alongside_exclusions(
    db_session,
):
    """Regression: 5 qualifying non-excluded events still unlock the
    trophy when the exclusions list is configured."""
    alice = await _make_viewer(db_session, "alice")
    await seed_achievements(db_session)
    await set_setting(
        db_session, "stats.exclusions",
        json.dumps([{"mode": "exact", "value": "Excluded Theme"}]),
    )

    base = datetime(2026, 5, 6, 20, 0, tzinfo=timezone.utc)
    for i in range(5):
        db_session.add(_qualifying_event(
            user_name=alice.username, idx=i,
            item_name=f"Movie {i}", base=base,
        ))
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await _is_unlocked(db_session, alice.id, "secret_pipi")
