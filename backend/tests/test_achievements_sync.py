"""The same title as somebody else at the same time, through the real check."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from models.playback_stats import PlaybackSession
from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)
from tests._trophy_viewer_helpers import ach_unlocked, make_session, make_viewer


@pytest.mark.asyncio
async def test_secret_sync_unlocks_with_overlap_other_user(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    base = datetime(2026, 4, 10, 20, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-shared",
        started_at=base,
        ended_at=base + timedelta(hours=2),
    )
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-shared",
        started_at=base + timedelta(minutes=15),
        ended_at=base + timedelta(hours=1, minutes=45),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_sync")


# ── 6. secret_sync disjoint windows ─────────────────────────────────────


@pytest.mark.asyncio
async def test_secret_sync_blocked_without_overlap(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-shared",
        started_at=datetime(2026, 4, 10, 20, 0, tzinfo=timezone.utc),
        ended_at=datetime(2026, 4, 10, 22, 0, tzinfo=timezone.utc),
    )
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-shared",
        started_at=datetime(2026, 4, 11, 9, 0, tzinfo=timezone.utc),
        ended_at=datetime(2026, 4, 11, 11, 0, tzinfo=timezone.utc),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_sync")


# ── 7. secret_sync anti-trivial guard ───────────────────────────────────


@pytest.mark.asyncio
async def test_secret_sync_blocked_when_single_user_universe(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    base = datetime(2026, 4, 10, 20, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-shared",
        started_at=base,
        ended_at=base + timedelta(hours=2),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_sync")


# ── 8. secret_sync ignores same-user multi-device binge ─────────────────


@pytest.mark.asyncio
async def test_secret_sync_blocked_when_same_user_self_join(db_session):
    """Alice on TV + Alice on phone watching the same movie at the same
    time must not unlock In Sync — both rows share her Emby user_id."""
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    base = datetime(2026, 4, 10, 20, 0, tzinfo=timezone.utc)
    # Alice TV
    db_session.add(PlaybackSession(
        session_key="sess-alice-tv",
        user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-shared",
        item_name="Item movie-shared",
        item_type="Movie",
        device_name="TV",
        library_name="Movies",
        started_at=base,
        last_seen_at=base + timedelta(hours=2),
        ended_at=base + timedelta(hours=2),
        is_active=False,
    ))
    # Alice phone — same Emby user_id, overlapping window.
    db_session.add(PlaybackSession(
        session_key="sess-alice-phone",
        user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-shared",
        item_name="Item movie-shared",
        item_type="Movie",
        device_name="Phone",
        library_name="Movies",
        started_at=base + timedelta(minutes=10),
        last_seen_at=base + timedelta(hours=1, minutes=30),
        ended_at=base + timedelta(hours=1, minutes=30),
        is_active=False,
    ))
    # Bob exists in the DB to satisfy the anti-trivial guard, but does
    # NOT touch ``movie-shared`` so In Sync truly depends on the
    # cross-user same-item join.
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-bob-only",
        started_at=datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc),
        ended_at=datetime(2026, 5, 1, 13, 0, tzinfo=timezone.utc),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_sync")
