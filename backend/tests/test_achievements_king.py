"""The king, twelve months in a row ahead of everybody, through the real check."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)
from tests._trophy_viewer_helpers import ach_unlocked, make_session, make_viewer


def _month_start(year: int, month: int) -> datetime:
    # Avoid 12:00 UTC: it triggers the unrelated ``secret_gourmet`` lunch
    # window check, which has a preexisting SQLite-only bug when the test
    # produces >= 7 distinct noon dates.
    return datetime(year, month, 1, 14, 0, tzinfo=timezone.utc)


def _seed_alice_top_month(db, alice_username: str, year: int, month: int) -> None:
    """Alice 2h, Bob 1h: Alice wins this month and the N>=2 guard passes."""
    start = _month_start(year, month)
    make_session(
        db,
        emby_user_id="emby-alice",
        user_name=alice_username,
        item_id=f"movie-alice-{year}-{month}",
        started_at=start,
        ended_at=start + timedelta(hours=2),
        suffix=f"alice-{year}-{month}",
    )
    make_session(
        db,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id=f"movie-bob-{year}-{month}",
        started_at=start + timedelta(hours=3),
        ended_at=start + timedelta(hours=4),
        suffix=f"bob-{year}-{month}",
    )


def _seed_bob_top_month(db, alice_username: str, year: int, month: int) -> None:
    """Bob 3h, Alice 1h: Bob wins this month."""
    start = _month_start(year, month)
    make_session(
        db,
        emby_user_id="emby-alice",
        user_name=alice_username,
        item_id=f"movie-alice-{year}-{month}",
        started_at=start,
        ended_at=start + timedelta(hours=1),
        suffix=f"alice-{year}-{month}",
    )
    make_session(
        db,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id=f"movie-bob-{year}-{month}",
        started_at=start + timedelta(hours=2),
        ended_at=start + timedelta(hours=5),
        suffix=f"bob-{year}-{month}",
    )


def _seed_alice_only_month(db, alice_username: str, year: int, month: int) -> None:
    """Alice alone (single user) — month is skipped by the N>=2 guard."""
    start = _month_start(year, month)
    make_session(
        db,
        emby_user_id="emby-alice",
        user_name=alice_username,
        item_id=f"movie-alice-only-{year}-{month}",
        started_at=start,
        ended_at=start + timedelta(hours=1),
        suffix=f"alice-only-{year}-{month}",
    )


def _iter_consecutive_months(start_year: int, start_month: int, count: int):
    year, month = start_year, start_month
    for _ in range(count):
        yield year, month
        month += 1
        if month > 12:
            month = 1
            year += 1


@pytest.mark.asyncio
async def test_king_unlocks_with_12_consecutive_top1_months(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    for year, month in _iter_consecutive_months(2025, 1, 12):
        _seed_alice_top_month(db_session, alice.username, year, month)
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_king")


@pytest.mark.asyncio
async def test_king_blocked_with_11_consecutive_months(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    for year, month in _iter_consecutive_months(2025, 1, 11):
        _seed_alice_top_month(db_session, alice.username, year, month)
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_king")


@pytest.mark.asyncio
async def test_king_blocked_when_overtaken_one_month(db_session):
    """8 Alice-king months, 1 Bob-king month, 8 more Alice-king months —
    longest run is 8, well below the 12 required."""
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    months = list(_iter_consecutive_months(2024, 1, 17))
    for year, month in months[:8]:
        _seed_alice_top_month(db_session, alice.username, year, month)
    bob_year, bob_month = months[8]
    _seed_bob_top_month(db_session, alice.username, bob_year, bob_month)
    for year, month in months[9:]:
        _seed_alice_top_month(db_session, alice.username, year, month)
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_king")


@pytest.mark.asyncio
async def test_king_blocked_when_single_user_universe(db_session):
    """Anti-trivial guard: a single-user instance must not unlock the king
    even with 24+ months of dominant activity."""
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    for year, month in _iter_consecutive_months(2024, 1, 24):
        _seed_alice_only_month(db_session, alice.username, year, month)
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_king")


@pytest.mark.asyncio
async def test_king_chain_continues_through_months_skipped_by_n2_rule(db_session):
    """10 qualifying king months, then 2 single-user months (skipped, do not
    break the chain), then 2 qualifying king months → chain reaches 12."""
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    months = list(_iter_consecutive_months(2024, 1, 14))
    for year, month in months[:10]:
        _seed_alice_top_month(db_session, alice.username, year, month)
    for year, month in months[10:12]:
        _seed_alice_only_month(db_session, alice.username, year, month)
    for year, month in months[12:]:
        _seed_alice_top_month(db_session, alice.username, year, month)
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_king")
