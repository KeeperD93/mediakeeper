"""Trophies through the real check: an empty catalogue, the first tier, the placeholders, the admin tools."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from models.playback_stats import LibraryCache, PlaybackSession
from models.portal.achievement import Achievement
from services.portal.achievement_defs_constants import PLACEHOLDER_IDS
from services.portal.achievements import (
    check_all_achievements,
    get_achievements_for_profile,
    safe_check_all_achievements,
    seed_achievements,
)
from services.portal.admin_debug import (
    admin_lock_achievement,
    admin_unlock_achievement,
)
from tests._trophy_viewer_helpers import ach_unlocked, make_user_and_profile


@pytest.mark.asyncio
async def test_empty_state_returns_no_unlocks(db_session):
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    unlocks = await check_all_achievements(db_session, user.id)

    assert unlocks == []


# ── 2. Smoke: ten distinct watches unlock movie_buff_1 (Bronze = 10) ────


@pytest.mark.asyncio
async def test_ten_movie_plays_unlock_movie_buff_bronze(db_session):
    user, _ = await make_user_and_profile(db_session)
    db_session.add(LibraryCache(lib_id="movies", name="Movies"))
    await db_session.commit()
    await seed_achievements(db_session)

    started = datetime(2026, 4, 11, 14, 0, tzinfo=timezone.utc)
    db_session.add_all([
        PlaybackSession(
            session_key=f"m{i}",
            user_id="emby-viewer",
            user_name=user.username,
            item_id=f"movie-{i}",
            item_name=f"Movie {i}",
            item_type="Movie",
            library_name="Movies",
            started_at=started + timedelta(hours=i),
            last_seen_at=started + timedelta(hours=i, minutes=120),
            ended_at=started + timedelta(hours=i, minutes=120),
            completed_at=started + timedelta(hours=i, minutes=110),
            is_active=False,
        )
        for i in range(10)
    ])
    await db_session.commit()

    unlocks = await check_all_achievements(db_session, user.id)

    assert "movie_buff_1" in {u["achievement_id"] for u in unlocks}


@pytest.mark.asyncio
async def test_placeholder_ids_excluded_from_profile_payload(db_session):
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    payload = await get_achievements_for_profile(db_session, user.id)
    exposed_ids = {item["id"] for item in payload["items"]}

    # No placeholder leaks into the items list…
    assert PLACEHOLDER_IDS.isdisjoint(exposed_ids)
    # …and the headline counter only counts the visible rows.
    assert payload["total_count"] == len(payload["items"])

    # The placeholders still live in the catalogue (so legacy unlocks
    # are preserved) — the runner just ignores them.
    rows = (await db_session.execute(select(Achievement.id))).scalars().all()
    assert PLACEHOLDER_IDS.issubset(set(rows))


# ── 12. Admin unlock service is idempotent and reversible ──────────────


@pytest.mark.asyncio
async def test_admin_unlock_then_lock_then_unlock_is_idempotent(db_session):
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    first = await admin_unlock_achievement(db_session, user.id, "movie_buff_1")
    assert first is not None
    assert first.get("unlocked") is True
    assert await ach_unlocked(db_session, user.id, "movie_buff_1")

    # Calling unlock a second time is a no-op flagged by ``already``.
    second = await admin_unlock_achievement(db_session, user.id, "movie_buff_1")
    assert second.get("already") is True

    # Lock removes the row entirely so progression restarts cleanly.
    await admin_lock_achievement(db_session, user.id, "movie_buff_1")
    assert not await ach_unlocked(db_session, user.id, "movie_buff_1")

    # And we can re-unlock from scratch without any persisted side effect
    # from the previous cycle.
    third = await admin_unlock_achievement(db_session, user.id, "movie_buff_1")
    assert third.get("unlocked") is True
    assert third.get("already") is False
    assert await ach_unlocked(db_session, user.id, "movie_buff_1")


# ── 13. Wrapper logs the source and stays silent on success ─────────────


@pytest.mark.asyncio
async def test_safe_wrapper_runs_check_with_source_label(db_session):
    user, _ = await make_user_and_profile(db_session)
    await seed_achievements(db_session)

    unlocks = await safe_check_all_achievements(
        db_session, user.id, source="manual_check", silent=False,
    )

    assert unlocks == []  # No data → no unlocks; no exception either.
