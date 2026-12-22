"""A title watched a year after it joined the library, through the real check."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services.portal.achievements import (
    check_all_achievements,
    seed_achievements,
)
from tests._trophy_viewer_helpers import (
    ach_unlocked,
    index_row,
    make_session,
    make_viewer,
)


@pytest.mark.asyncio
async def test_late_unlocks_when_content_added_over_1_year_ago(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    created = now - timedelta(days=400)
    index_row(db_session, item_id="movie-old", date_created=created)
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
    assert await ach_unlocked(db_session, alice.id, "secret_late")


@pytest.mark.asyncio
async def test_late_blocked_when_content_added_under_1_year(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    created = now - timedelta(days=200)
    index_row(db_session, item_id="movie-recent", date_created=created)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-recent",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert not await ach_unlocked(db_session, alice.id, "secret_late")


@pytest.mark.asyncio
async def test_late_blocked_when_date_created_null(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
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
    assert not await ach_unlocked(db_session, alice.id, "secret_late")


@pytest.mark.asyncio
async def test_late_unlocks_at_exact_365_day_boundary(db_session):
    alice = await make_viewer(db_session, "alice")
    await seed_achievements(db_session)

    now = datetime(2026, 4, 10, 18, 0, tzinfo=timezone.utc)
    created = now - timedelta(days=365)
    index_row(db_session, item_id="movie-boundary", date_created=created)
    make_session(
        db_session,
        emby_user_id="emby-alice",
        user_name=alice.username,
        item_id="movie-boundary",
        started_at=now,
        ended_at=now + timedelta(hours=1),
        suffix="alice",
    )
    await db_session.commit()

    await check_all_achievements(db_session, alice.id)
    assert await ach_unlocked(db_session, alice.id, "secret_late")
