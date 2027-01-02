"""The king, twelve months in a row ahead of everybody, through the real check."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from models.portal.xp_ledger import XpLedger
from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)
from services.portal.trophy_rules import _load
from tests._trophy_viewer_helpers import ach_unlocked, make_session, make_viewer


def _earned(db, user, year: int, month: int, xp: int, action: str = "watch_movie") -> None:
    db.add(XpLedger(
        user_id=user.id, action=action, reference=f"{user.username}-{year}-{month}-{action}", xp=xp,
        created_at=datetime(year, month, 15, tzinfo=timezone.utc),
    ))


def _month(db, alice, bob, year: int, month: int, hers: int = 40, his: int = 20) -> None:
    """The activity XP of both, none for whoever earned nothing."""
    for user, xp in ((alice, hers), (bob, his)):
        if xp:
            _earned(db, user, year, month, xp)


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
    alice, bob = await make_viewer(db_session, "alice"), await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    for year, month in _iter_consecutive_months(2025, 1, 12):
        _month(db_session, alice, bob, year, month)
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_king")


@pytest.mark.asyncio
async def test_king_blocked_with_11_consecutive_months(db_session):
    alice, bob = await make_viewer(db_session, "alice"), await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    for year, month in _iter_consecutive_months(2025, 1, 11):
        _month(db_session, alice, bob, year, month)
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_king")


@pytest.mark.asyncio
async def test_king_blocked_when_overtaken_one_month(db_session):
    """8 Alice-king months, 1 Bob-king month, 8 more Alice-king months —
    longest run is 8, well below the 12 required."""
    alice, bob = await make_viewer(db_session, "alice"), await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    months = list(_iter_consecutive_months(2024, 1, 17))
    for year, month in months[:8]:
        _month(db_session, alice, bob, year, month)
    bob_year, bob_month = months[8]
    _month(db_session, alice, bob, bob_year, bob_month, hers=20, his=40)
    for year, month in months[9:]:
        _month(db_session, alice, bob, year, month)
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
        _earned(db_session, alice, year, month, 40)
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_king")


@pytest.mark.asyncio
async def test_king_chain_continues_through_months_skipped_by_n2_rule(db_session):
    """10 qualifying king months, then 2 single-user months (skipped, do not
    break the chain), then 2 qualifying king months → chain reaches 12."""
    alice, bob = await make_viewer(db_session, "alice"), await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    months = list(_iter_consecutive_months(2024, 1, 14))
    for year, month in months[:10]:
        _month(db_session, alice, bob, year, month)
    for year, month in months[10:12]:
        _month(db_session, alice, bob, year, month, his=0)
    for year, month in months[12:]:
        _month(db_session, alice, bob, year, month)
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_king")


@pytest.mark.asyncio
async def test_king_loses_the_run_in_a_month_others_played_without_her(db_session):
    """Absent from June, when Bob and Carol were there: the months before no longer follow those after."""
    alice, bob = await make_viewer(db_session, "alice"), await make_viewer(db_session, "bob")
    carol = await make_viewer(db_session, "carol")
    await seed_achievements(db_session)

    months = list(_iter_consecutive_months(2024, 1, 17))
    for year, month in months:
        _month(db_session, alice, bob, year, month, hers=0 if (year, month) == (2024, 6) else 40)
        _earned(db_session, carol, year, month, 10)
    await db_session.commit()
    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_king")

    _month(db_session, alice, bob, 2025, 6)
    await db_session.commit()
    _load._rankings.invalidate()  # a minute later
    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_king")


@pytest.mark.asyncio
async def test_king_follows_the_ranking_players_see(db_session):
    """A window left open for days used to win the month. Trophies bring no place either, and a tie is
    a first place, there and for Competitor."""
    alice, bob = await make_viewer(db_session, "alice"), await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    for year, month in _iter_consecutive_months(2025, 1, 12):
        _month(db_session, alice, bob, year, month, hers=20, his=20)
        _earned(db_session, bob, year, month, 1000, action="achievement_unlocked")
        start = datetime(year, month, 3, tzinfo=timezone.utc)
        make_session(
            db_session, emby_user_id="emby-bob", user_name="bob", item_id=f"movie-{year}-{month}",
            started_at=start, ended_at=start + timedelta(days=5),
        )
    await db_session.commit()

    unlocks = await check_all_achievements(db_session, alice.id)
    assert {"secret_king", "competitor_6"} <= {unlock["achievement_id"] for unlock in unlocks}
