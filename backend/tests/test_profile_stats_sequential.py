"""The profile aggregation runs one query at a time.

An ``AsyncSession`` is not safe for concurrent tasks: a fan-out over the
request session either queues behind the asyncpg per-connection lock (no
gain) or, when the session has yet to open its connection, fails every
coroutine but the first. These probes fail as soon as two aggregations
overlap, so the fan-out cannot come back unnoticed.
"""
import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from models.portal.profile import UserProfile
from models.user import User
from services.portal import profile_stats

# Every aggregation ``get_profile_full`` calls, with a return value its
# unpacking accepts.
_AGGREGATIONS = {
    "compute_totals": (0, 0),
    "_compute_streak": 0,
    "compute_calendar_stats": {},
    "compute_most_rewatched": (None, None, None),
    "compute_genre_stats": [],
    "compute_longest_session": 0,
    "compute_media_type_ratio": {},
    "fetch_recent_watches": [],
    "fetch_my_requests": [],
    "fetch_next_to_finish": [],
    "compute_ranking": {},
    "year_to_invite_to": None,
}


class _Overlap:
    """Counts how many probes are inside the session at the same time."""

    def __init__(self) -> None:
        self.live = 0
        self.peak = 0
        self.calls: list[str] = []

    def probe(self, name: str, result):
        async def _run(*_args, **_kwargs):
            self.calls.append(name)
            self.live += 1
            self.peak = max(self.peak, self.live)
            # Hand the loop back: a gathered sibling would enter here.
            await asyncio.sleep(0)
            self.live -= 1
            return result

        return _run


async def _viewer(db) -> tuple[User, UserProfile]:
    user = User(username="alice", hashed_password="x", is_active=True)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    profile = UserProfile(
        user_id=user.id, display_name="alice", role="viewer", account_active=True,
    )
    db.add(profile)
    await db.commit()
    return user, profile


@pytest.mark.asyncio
async def test_profile_aggregations_never_share_the_session(db_session):
    user, profile = await _viewer(db_session)
    overlap = _Overlap()
    probes = {
        name: overlap.probe(name, result)
        for name, result in _AGGREGATIONS.items()
    }

    with patch.multiple(profile_stats, **probes):
        await profile_stats.get_profile_full(db_session, user, profile)

    assert overlap.calls == list(_AGGREGATIONS)
    assert overlap.peak == 1, (
        f"{overlap.peak} aggregations ran concurrently on one AsyncSession"
    )


@pytest.mark.asyncio
async def test_a_failing_aggregation_stops_the_page(db_session):
    """The caller sees the error instead of a page of empty blocks."""
    user, profile = await _viewer(db_session)
    probes = {name: AsyncMock(return_value=result) for name, result in _AGGREGATIONS.items()}
    probes["compute_genre_stats"] = AsyncMock(side_effect=RuntimeError("database down"))

    with patch.multiple(profile_stats, **probes):
        with pytest.raises(RuntimeError, match="database down"):
            await profile_stats.get_profile_full(db_session, user, profile)

    # Nothing after the failure was asked of the session.
    probes["compute_ranking"].assert_not_awaited()
