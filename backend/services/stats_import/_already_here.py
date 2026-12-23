"""The plays an import must leave out: MediaKeeper has them, by its own measure or from another list.

The other tool recorded the same evenings, and its backup holds two lists that overlap. Counted
twice, a play doubles the time watched and gives trophies too early.
"""
from collections import defaultdict
from collections.abc import Hashable, Iterator
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import IMPORTED_SESSION_KEY_PREFIXES
from models.playback_stats import PlaybackSession
from services.title_evidence import plain

# The same titles come again and again in a history.
_plain = lru_cache(maxsize=65_536)(plain)


class _Span(NamedTuple):
    start: datetime
    end: datetime
    source: str


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _source(session_key: str) -> str:
    """Which list a play comes from, empty for the measure of MediaKeeper. Two plays of one list
    are two plays."""
    return next((prefix for prefix in IMPORTED_SESSION_KEY_PREFIXES if session_key.startswith(prefix)), "")


def _names(play, episode_id: str | None = None) -> Iterator[Hashable]:
    """All that may tell the title of a play: one in common is enough."""
    if item_id := episode_id or play.item_id:
        yield "id", item_id
    series = _plain(play.series_name)
    if series and play.season_number is not None and play.episode_number is not None:
        yield "place", series, play.season_number, play.episode_number
    if name := _plain(play.item_name):
        yield "name", play.item_type, series, name


def _shared(first: tuple[datetime, datetime], spans: list[_Span]) -> timedelta:
    start, end = first
    return sum((max(min(end, span.end) - max(start, span.start), timedelta()) for span in spans), timedelta())


class PlaysHere:
    """The plays of each member, by title. Those imported join them as they are accepted."""

    def __init__(self) -> None:
        self._spans: dict[tuple[str, Hashable], list[_Span]] = defaultdict(list)

    @classmethod
    async def load(cls, db: AsyncSession) -> "PlaysHere":
        plays = cls()
        for row in await db.execute(select(
            PlaybackSession.session_key, PlaybackSession.user_id, PlaybackSession.item_id, PlaybackSession.item_type,
            PlaybackSession.item_name, PlaybackSession.series_name, PlaybackSession.season_number,
            PlaybackSession.episode_number, PlaybackSession.started_at, PlaybackSession.ended_at,
            PlaybackSession.last_seen_at,
        ).where(PlaybackSession.started_at.is_not(None))):
            plays.add(row)
        return plays

    def add(self, play, episode_id: str | None = None) -> None:
        start, end = _aware(play.started_at), _aware(play.ended_at or play.last_seen_at or play.started_at)
        span = _Span(start, max(start, end), _source(play.session_key))
        for name in _names(play, episode_id):
            self._spans[play.user_id, name].append(span)

    def hold(self, play, seconds: int, episode_id: str | None = None) -> bool:
        """Whether at least half of this imported play is already here, from another source.

        Half: the one MediaKeeper joined on the way, as it started, is worth its first part. The
        date it bears may be that of its start or of its end: it is looked for on both sides."""
        source, moment, length = _source(play.session_key), _aware(play.started_at), timedelta(seconds=seconds)
        spans = list({
            span for name in _names(play, episode_id) for span in self._spans.get((play.user_id, name), ())
            if span.source != source
        })
        if not length:
            return any(span.start <= moment <= span.end for span in spans)
        return max(_shared((moment, moment + length), spans), _shared((moment - length, moment), spans)) >= length / 2
