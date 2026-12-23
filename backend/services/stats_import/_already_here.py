"""The days an import must leave alone: something was recorded then, by MediaKeeper or by another list.

The other tool watched the same evenings. The same play is not the same there: dated when its player
closed, hours after a last pause, with the sittings of an evening added up, under other ids, on another
clock. No comparison of two plays is certain, and one counted twice gives trophies too early. But a tool
that recorded a play was running, and recorded the others: its days need nothing from anybody else.
"""
import asyncio
from calendar import timegm
from collections.abc import Container
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackSession

# On each side of a play: a night of pause, or a clock at the other end of the world.
_HOURS_AROUND = 12
_ENTRIES_BETWEEN_BREATHS = 500


async def breathe(count: int) -> None:
    """Give the application its turn now and then: it goes on answering during a long import."""
    if count % _ENTRIES_BETWEEN_BREATHS == 0:
        await asyncio.sleep(0)


def _hour(moment: datetime) -> int:
    return timegm(moment.utctimetuple()) // 3600


class HoursRecorded:
    """The hours at which a play started or ended, whoever watched it."""

    def __init__(self, hours: set[int] | None = None) -> None:
        self._hours = hours or set()

    @classmethod
    async def load(cls, db: AsyncSession, but: Container[str]) -> "HoursRecorded":
        """All that is here, ``but`` the plays an earlier import brought from the same backup."""
        recorded = cls()
        rows = await db.stream(select(
            PlaybackSession.session_key, PlaybackSession.started_at,
            func.coalesce(PlaybackSession.ended_at, PlaybackSession.last_seen_at, PlaybackSession.started_at),
        ).where(PlaybackSession.started_at.is_not(None)).execution_options(yield_per=_ENTRIES_BETWEEN_BREATHS))
        async for key, start, end in rows:
            if key not in but:
                recorded.add(start, end)
        return recorded

    def copy(self) -> "HoursRecorded":
        return HoursRecorded(set(self._hours))

    def add(self, start: datetime, end: datetime) -> None:
        self._hours |= {_hour(start), _hour(end)}

    def around(self, start: datetime, end: datetime) -> bool:
        return not self._hours.isdisjoint(range(_hour(start) - _HOURS_AROUND, _hour(end) + _HOURS_AROUND + 1))
