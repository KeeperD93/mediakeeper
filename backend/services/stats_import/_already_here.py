"""The plays an import must leave out: MediaKeeper has them, by its own measure or from another list.

The other tool recorded the same evenings, and its backup holds two lists that overlap. Counted
twice, a play doubles the time watched and gives trophies too early.

Their dates do not say where a play lies. One list gives the moment the player was closed, hours
after a last pause, and adds up the sittings that follow each other; the other gives the start, on
the clock of the media server. So the time watched is compared, not its place: what is here of a
title around that moment answers for an imported play, and for one only.
"""
import asyncio
from collections import defaultdict
from collections.abc import Collection, Hashable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import IMPORTED_SESSION_KEY_PREFIXES
from models.playback_stats import PlaybackSession
from services.title_evidence import plain

_AROUND = timedelta(hours=12)
# How late MediaKeeper may see a play begin and still have measured all of it.
_FROM_THE_START = timedelta(minutes=2)
_ENTRIES_BETWEEN_BREATHS = 500

# The same titles come again and again in a history.
_plain = lru_cache(maxsize=65_536)(plain)


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


async def breathe(count: int) -> None:
    """Give the application its turn now and then: it goes on answering during a long import."""
    if count % _ENTRIES_BETWEEN_BREATHS == 0:
        await asyncio.sleep(0)


@dataclass(slots=True, eq=False)
class _Play:
    start: datetime
    end: datetime
    seconds: int
    # Which list of this backup it comes from, empty for what was here before. Two plays of one
    # list are two plays.
    source: str
    # The seconds that already answered for a play, by the list of that one.
    answered: dict[str, int] = field(default_factory=dict)

    def left_for(self, source: str) -> int:
        return self.seconds - self.answered.get(source, 0)

    def answer(self, source: str, seconds: int) -> int:
        """Answer for as many of these seconds as it can, and return how many."""
        given = min(self.left_for(source), seconds)
        self.answered[source] = self.answered.get(source, 0) + given
        return given


def _names(play, episode_id: str | None = None) -> Iterator[Hashable]:
    """All that may tell the title of a play: one in common is enough."""
    if item_id := episode_id or play.item_id:
        yield "id", item_id
    series = _plain(play.series_name)
    if series and play.season_number is not None and play.episode_number is not None:
        yield "place", series, play.season_number, play.episode_number
    if name := _plain(play.item_name):
        yield "name", series, name


class PlaysHere:
    """The plays of each member, by title. Those imported join them as they are accepted."""

    def __init__(self, backup: Collection[str] = ()) -> None:
        # The keys the plays of this backup bear here: an earlier import may have brought some.
        self._backup = backup
        self._plays: dict[tuple[str, Hashable], list[_Play]] = defaultdict(list)
        self._accounts: dict[str, set[str]] = defaultdict(set)

    @classmethod
    async def load(cls, db: AsyncSession, backup: Collection[str]) -> "PlaysHere":
        here = cls(backup)
        rows = await db.stream(select(
            PlaybackSession.session_key, PlaybackSession.user_id, PlaybackSession.user_name, PlaybackSession.item_id,
            PlaybackSession.item_name, PlaybackSession.series_name, PlaybackSession.season_number,
            PlaybackSession.episode_number, PlaybackSession.started_at, PlaybackSession.ended_at,
            PlaybackSession.last_seen_at, PlaybackSession.watched_seconds,
        ).where(PlaybackSession.started_at.is_not(None)).execution_options(yield_per=_ENTRIES_BETWEEN_BREATHS))
        async for row in rows:
            here.add(row)
        return here

    def _source(self, session_key: str) -> str:
        if session_key not in self._backup:
            return ""
        return next(prefix for prefix in IMPORTED_SESSION_KEY_PREFIXES if session_key.startswith(prefix))

    def _accounts_of(self, play) -> set[str]:
        """The server never has two accounts of one name at once: another one is that of the same member,
        made again or merged since."""
        return {play.user_id} | self._accounts.get(_plain(play.user_name), set())

    def add(self, play, episode_id: str | None = None) -> None:
        start = _aware(play.started_at)
        end = max(start, _aware(play.ended_at or play.last_seen_at or play.started_at))
        kept = _Play(start, end, play.watched_seconds or 0, self._source(play.session_key))
        for name in _names(play, episode_id):
            self._plays[play.user_id, name].append(kept)
        if member := _plain(play.user_name):
            self._accounts[member].add(play.user_id)

    def hold(self, play, episode_id: str | None = None, *, dated_at_its_end: bool = False) -> bool:
        """Whether this imported play is already here: seen from its start, or at least half of it."""
        source, seconds = self._source(play.session_key), play.watched_seconds
        start, end = _aware(play.started_at), _aware(play.ended_at)
        # Dated by the player that closed, nothing of it came after. Else its clock may be hours off.
        latest = end if dated_at_its_end else end + _AROUND
        titles = [(account, name) for account in self._accounts_of(play) for name in _names(play, episode_id)]
        around = {
            id(kept): kept for title in titles for kept in self._plays.get(title, ())
            if kept.source != source and kept.start < latest and kept.end > start - _AROUND
        }.values()
        if not seconds:
            return any(kept.start <= end and start <= kept.end for kept in around)
        around = [kept for kept in around if kept.left_for(source) > 0]
        # Left on, a player goes on counting in the other tool alone: from the same start, the measure
        # of MediaKeeper is the good one. Not what is left of one: two tools never count quite the same.
        same_start = any(kept.start <= start + _FROM_THE_START and not kept.answered.get(source) for kept in around)
        if not same_start and sum(kept.left_for(source) for kept in around) < seconds / 2:
            return False
        for kept in sorted(around, key=lambda kept: abs(kept.end - end)):
            seconds -= kept.answer(source, seconds)
            if not seconds:
                break
        return True
