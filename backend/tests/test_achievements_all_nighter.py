"""The all-nighter and the no-life, through the real check."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)
from tests._trophy_viewer_helpers import ach_unlocked, make_session, make_viewer


@pytest.mark.asyncio
async def test_allnight_unlocks_with_continuous_session_22_to_06(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    start = datetime(2026, 4, 10, 22, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-1",
        started_at=start,
        ended_at=start + timedelta(hours=8),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_allnight")


@pytest.mark.asyncio
async def test_allnight_unlocks_with_chain_of_sessions_with_short_gaps(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    base = datetime(2026, 4, 10, 22, 0, tzinfo=timezone.utc)
    # Session 1: 22:00 → 00:00 (2h)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-1",
        started_at=base,
        ended_at=base + timedelta(hours=2),
        suffix="a",
    )
    # 3-minute toilet break, then session 2: 00:03 → 03:00 (~3h)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-2",
        started_at=base + timedelta(hours=2, minutes=3),
        ended_at=base + timedelta(hours=5),
        suffix="b",
    )
    # 4-minute device handoff, then session 3: 03:04 → 06:10
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-3",
        started_at=base + timedelta(hours=5, minutes=4),
        ended_at=base + timedelta(hours=8, minutes=10),
        suffix="c",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_allnight")


@pytest.mark.asyncio
async def test_allnight_blocked_when_gap_exceeds_5min(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    base = datetime(2026, 4, 10, 22, 0, tzinfo=timezone.utc)
    # 22:00 → 00:00, then 10-minute gap, then 00:10 → 06:05.
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-1",
        started_at=base,
        ended_at=base + timedelta(hours=2),
        suffix="a",
    )
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-2",
        started_at=base + timedelta(hours=2, minutes=10),
        ended_at=base + timedelta(hours=8, minutes=5),
        suffix="b",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_allnight")


@pytest.mark.asyncio
async def test_allnight_blocked_when_window_incomplete(db_session):
    """Starts at 23:00, ends at 04:00 — neither anchor (22:00 → 06:00) fits."""
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    start = datetime(2026, 4, 10, 23, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-1",
        started_at=start,
        ended_at=start + timedelta(hours=5),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_allnight")


@pytest.mark.asyncio
async def test_allnight_blocked_outside_22_06_window(db_session):
    """Daytime 8h binge (12:00 → 20:00) cannot satisfy the all-nighter window."""
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    start = datetime(2026, 4, 10, 12, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-1",
        started_at=start,
        ended_at=start + timedelta(hours=8),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_allnight")


@pytest.mark.asyncio
async def test_no_life_unlocks_with_24h_in_48h_sliding_window(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    base = datetime(2026, 3, 1, 8, 0, tzinfo=timezone.utc)
    # 24 sessions of 1h each, started one per hour → 24h cumulative within
    # a 24h span (well inside the 48h sliding window).
    for i in range(24):
        make_session(
            db_session,
            emby_user_id="emby-alice",
            user_name=alice.username,
            item_id=f"movie-{i}",
            started_at=base + timedelta(hours=i),
            ended_at=base + timedelta(hours=i + 1),
            suffix=str(i),
        )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_no_life")


@pytest.mark.asyncio
async def test_no_life_blocked_with_23h_55min_in_48h(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    base = datetime(2026, 3, 1, 8, 0, tzinfo=timezone.utc)
    # 23 sessions of 1h + 1 of 55 min, all packed into < 48h → 23h 55min total.
    for i in range(23):
        make_session(
            db_session,
            emby_user_id="emby-alice",
            user_name=alice.username,
            item_id=f"movie-{i}",
            started_at=base + timedelta(hours=i),
            ended_at=base + timedelta(hours=i + 1),
            suffix=str(i),
        )
    short_start = base + timedelta(hours=23)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-short",
        started_at=short_start,
        ended_at=short_start + timedelta(minutes=55),
        suffix="short",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_no_life")


@pytest.mark.asyncio
async def test_no_life_blocked_when_24h_spread_over_72h(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    base = datetime(2026, 3, 1, 8, 0, tzinfo=timezone.utc)
    # 24 hour-long sessions spaced 3h apart → 72h span, no 48h window
    # ever holds more than 16h.
    for i in range(24):
        start = base + timedelta(hours=i * 3)
        make_session(
            db_session,
            emby_user_id="emby-alice",
            user_name=alice.username,
            item_id=f"movie-{i}",
            started_at=start,
            ended_at=start + timedelta(hours=1),
            suffix=str(i),
        )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_no_life")
