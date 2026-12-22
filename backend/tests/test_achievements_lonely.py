"""The lonely new year, through the real check."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)
from tests._trophy_viewer_helpers import ach_unlocked, make_session, make_viewer


@pytest.mark.asyncio
async def test_secret_lonely_unlocks_when_alone_on_nye(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    nye = datetime(2025, 12, 31, 22, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-1",
        started_at=nye,
        ended_at=nye + timedelta(hours=2),
    )
    # Bob has activity but nowhere near alice's NYE window — no overlap.
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-2",
        started_at=datetime(2025, 7, 15, 14, 0, tzinfo=timezone.utc),
        ended_at=datetime(2025, 7, 15, 16, 0, tzinfo=timezone.utc),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_lonely")


# ── 2. secret_lonely blocked by overlap ─────────────────────────────────


@pytest.mark.asyncio
async def test_secret_lonely_blocked_when_overlap_exists(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    nye = datetime(2025, 12, 31, 22, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-1",
        started_at=nye,
        ended_at=nye + timedelta(hours=2),
    )
    # Bob's session overlaps alice's NYE window.
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-bob",
        started_at=nye + timedelta(minutes=30),
        ended_at=nye + timedelta(hours=1, minutes=30),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_lonely")


# ── 3. secret_lonely outside NYE window ─────────────────────────────────


@pytest.mark.asyncio
async def test_secret_lonely_blocked_outside_nye_dates(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    summer = datetime(2025, 7, 15, 22, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-1",
        started_at=summer,
        ended_at=summer + timedelta(hours=2),
    )
    # Bob exists (so the universe has 2 distinct users) but never
    # overlaps — yet the date itself is wrong, so no unlock.
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-2",
        started_at=datetime(2026, 3, 1, 10, 0, tzinfo=timezone.utc),
        ended_at=datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_lonely")


# ── 4. secret_lonely anti-trivial guard ─────────────────────────────────


@pytest.mark.asyncio
async def test_secret_lonely_blocked_when_single_user_universe(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    nye = datetime(2025, 12, 31, 22, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-1",
        started_at=nye,
        ended_at=nye + timedelta(hours=2),
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_lonely")
