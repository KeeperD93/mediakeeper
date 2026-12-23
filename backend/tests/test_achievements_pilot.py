"""The first viewer of a title freshly added, through the real check."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)
from services.portal.trophy_rules._company import PILOT_FRESHNESS
from tests._trophy_viewer_helpers import (
    ach_unlocked,
    index_row,
    make_session,
    make_viewer,
)


@pytest.mark.asyncio
async def test_pilot_unlocks_when_first_viewer_on_fresh_content(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    created = now - timedelta(days=5)
    index_row(db_session, item_id="movie-fresh", date_created=created)
    # Bob has a session on a *different* item so the universe is N>=2,
    # but Alice is the only one to have seen the fresh item.
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-other",
        started_at=now - timedelta(days=10),
        ended_at=now - timedelta(days=10) + timedelta(hours=1),
        suffix="bob-other",
    )
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-fresh",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice-fresh",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_pilot")


@pytest.mark.asyncio
async def test_pilot_blocked_when_not_first_viewer(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    created = now - timedelta(days=3)
    index_row(db_session, item_id="movie-fresh", date_created=created)
    # Bob saw the item 1 hour before Alice.
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-fresh",
        started_at=now - timedelta(hours=1),
        ended_at=now,
        suffix="bob",
    )
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-fresh",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_pilot")


@pytest.mark.asyncio
async def test_pilot_blocked_when_content_not_fresh(db_session):
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    # Item was added 60 days ago — well outside PILOT_FRESHNESS.
    created = now - PILOT_FRESHNESS - timedelta(days=30)
    index_row(db_session, item_id="movie-old", date_created=created)
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-other",
        started_at=now - timedelta(days=10),
        ended_at=now - timedelta(days=10) + timedelta(hours=1),
        suffix="bob",
    )
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-old",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_pilot")


@pytest.mark.asyncio
async def test_pilot_blocked_when_date_created_null(db_session):
    """No index row → no metadata → pilot cannot fire even if Alice is the
    sole viewer. The trophy demands a *proven* freshness claim."""
    alice = await make_viewer(db_session, "alice")
    await make_viewer(db_session, "bob")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    make_session(
        db_session,
        emby_user_id="emby-bob",
        user_name="bob",
        item_id="movie-other",
        started_at=now - timedelta(days=10),
        ended_at=now - timedelta(days=10) + timedelta(hours=1),
        suffix="bob",
    )
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-no-meta",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_pilot")


@pytest.mark.asyncio
async def test_pilot_blocked_when_single_user_universe(db_session):
    """Anti-trivial guard: a single-user instance must not unlock pilot
    even with a textbook fresh-first-viewer match."""
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    created = now - timedelta(days=5)
    index_row(db_session, item_id="movie-fresh", date_created=created)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-fresh",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_pilot")
