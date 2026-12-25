"""What stands out in a year, each asked of whoever already answers for it."""
from collections import Counter
from collections.abc import Collection, Iterable
from datetime import UTC, date
from itertools import batched
from operator import attrgetter
from typing import Final

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.requests import REQUEST_AVAILABLE
from constants.tmdb_media import TMDB_MEDIA_MOVIE
from models.playback_stats import PlaybackSession
from models.portal.achievement import Achievement, UserAchievement
from models.portal.event import MKEvent
from models.portal.finished_series import FinishedSeries
from models.portal.request import MediaRequest
from services.portal.play_streak import current_run, record_days
from services.portal.profile_stats_playback import (
    compute_longest_session,
    compute_totals,
)
from services.portal.streak_pauses import load_paused_days
from services.portal.trophy_rules import Kept, Player, still_finished
from services.portal.trophy_rules._counters import _took_place
from services.portal.trophy_rules._rows import PLAY_COLUMNS, play_of
from services.portal.watch_days import watch_days

from ._titles import TitleKey, Titles
from ._years import MIN_WATCHED_SECONDS, Asked

_WHOLE_SERIES: Final[str] = "series_completed"
# The least the year before must hold, in minutes, for a comparison to say something.
_ENOUGH_TO_COMPARE: Final[int] = 10 * 60
# The databases take some 32,000 values in one query.
_KEYS_AT_ONCE: Final[int] = 10_000


async def records_of(db: AsyncSession, asked: Asked, years: Collection[int], player: Player, titles: Titles) -> dict:
    """A record nobody can tell for certain, or that there is none of, is ``None`` or nought."""
    return {
        "longest_session": await compute_longest_session(db, asked.plays, asked.excluded),
        "streak": _longest_run(player, asked.year, await load_paused_days(db)),
        "series_finished": await _series_finished(db, asked, player),
        "year_before": await _year_before(db, asked, years),
        "rewatched": _rewatched(player, titles),
        "first_title": _first_title(player, titles),
        "requests_served": await _requests_served(db, asked),
        "evenings_held": await _evenings_held(db, asked),
    }


def _longest_run(player: Player, year: int, paused: Collection[date]) -> dict | None:
    """The most days in a row with something watched, those of ``year`` alone."""
    days = {day for day in watch_days(player.plays, player.zone) if day.year == year}
    record = record_days(days, paused)
    if len(record) < 2:
        return None
    run = current_run(days, record[-1], paused)
    return {"days": len(run), "from": run[0].isoformat(), "to": run[-1].isoformat()}


def _rewatched(player: Player, titles: Titles) -> dict | None:
    """The film watched to its end the most times, from the second one on."""
    times = Counter(key for play in player.finished if (key := TitleKey.of(play)) and key.media_type == TMDB_MEDIA_MOVIE)
    most = min(times, key=lambda key: (-times[key], key.name, key.item_id or ""), default=None)
    return {"title": titles.line(most), "times": times[most]} if most and times[most] > 1 else None


def _first_title(player: Player, titles: Titles) -> dict | None:
    for play in player.dated:
        if play.counted_seconds >= MIN_WATCHED_SECONDS and (key := TitleKey.of(play)):
            return {"title": titles.line(key), "day": play.local_start.date().isoformat()}
    return None


async def _year_before(db: AsyncSession, asked: Asked, years: Collection[int]) -> dict | None:
    """A year under way is not compared with a whole one."""
    before = asked.of(asked.year - 1)
    if asked.in_progress or before.year not in years:
        return None
    _, minutes = await compute_totals(db, before.plays, asked.excluded)
    return {"year": before.year, "minutes": minutes} if minutes >= _ENOUGH_TO_COMPARE else None


async def _requests_served(db: AsyncSession, asked: Asked) -> int:
    """Theirs that became available in the year. One served before its day was kept is of no year."""
    return await db.scalar(select(func.count(MediaRequest.id)).where(
        MediaRequest.user_id == asked.user_id, MediaRequest.status == REQUEST_AVAILABLE,
        MediaRequest.available_at >= asked.start, MediaRequest.available_at < asked.end,
    )) or 0


async def _evenings_held(db: AsyncSession, asked: Asked) -> int:
    """Theirs that somebody came to, as the trophy counts them."""
    return await db.scalar(select(func.count(MKEvent.id)).where(
        MKEvent.creator_user_id == asked.user_id, _took_place(asked.user_id),
        MKEvent.scheduled_at >= asked.start, MKEvent.scheduled_at < min(asked.end, asked.now.astimezone(UTC)),
    )) or 0


async def _series_finished(db: AsyncSession, asked: Asked, player: Player) -> int | None:
    """The series watched whole whose last episode is of the year, among those kept for the trophy. ``None``
    once its last tier is held: nobody keeps the next ones any more."""
    if await _nothing_left_to_keep(db, asked):
        return None
    of_the_year = {play.session_key for play in player.finished}
    kept = [
        Kept(row.series_key, 0, frozenset(row.plays)) for row in await db.execute(
            select(FinishedSeries.series_key, FinishedSeries.plays)
            .where(FinishedSeries.user_id == asked.user_id, FinishedSeries.season_number == 0)
        ) if not of_the_year.isdisjoint(row.plays)
    ]
    others = await _finished_among(db, asked, {key for one in kept for key in one.plays} - of_the_year)
    last_plays = (
        max(one.watched, key=attrgetter("completed_at")) for one in still_finished(kept, [*player.finished, *others])
    )
    return sum(play.session_key in of_the_year for play in last_plays)


async def _nothing_left_to_keep(db: AsyncSession, asked: Asked) -> bool:
    return await db.scalar(
        select(UserAchievement.id).join(Achievement, Achievement.id == UserAchievement.achievement_id).where(
            UserAchievement.user_id == asked.user_id, UserAchievement.unlocked.is_(True),
            Achievement.condition_type == _WHOLE_SERIES, Achievement.next_tier_id.is_(None),
            or_(UserAchievement.unlocked_at.is_(None), UserAchievement.unlocked_at < asked.end),
        ).limit(1)
    ) is not None


async def _finished_among(db: AsyncSession, asked: Asked, keys: Iterable[str]) -> list:
    """Their plays of the other years under these keys that reached the end."""
    plays = []
    for some in batched(sorted(keys), _KEYS_AT_ONCE, strict=False):
        rows = await db.execute(select(*PLAY_COLUMNS).where(
            asked.theirs, *asked.excluded, PlaybackSession.session_key.in_(some),
        ))
        plays += [play for row in rows if (play := play_of(row, asked.zone)).completed_at]
    return plays
