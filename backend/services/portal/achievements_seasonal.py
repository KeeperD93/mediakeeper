"""Unlock years of the dated secrets, for the year badges on the profile.

The years come from the rules of the trophies themselves. They used to come
from queries of their own, which read the day in the zone of the database
rather than the instance, and skipped the genre and the movie the rules ask
for: a badge could claim a year the trophy was never earned on, and miss the
year it was. One rule, one answer.
"""
from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime, tzinfo
from typing import NamedTuple

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from services.instance_time import get_instance_zone, to_local
from services.portal.achievements_utils import _build_playback_user_filter
from services.portal.exclusions import get_exclusion_filters
from services.portal.trophy_rules import (
    MOVIE,
    RULES,
    Player,
    Rule,
    Title,
    finished_at,
    load_titles,
)

_NEW_YEAR = "secret_newyear"
# The dated secrets a year badge is shown under. Each one's id is also its
# condition_type, which is the key the rules are held by.
SEASONAL_IDS: tuple[str, ...] = (
    "secret_christmas",
    "secret_halloween",
    "secret_valentine",
    "secret_easter",
    _NEW_YEAR,
    "secret_summer",
    "secret_friday13",
)

# Everything these seven rules read of a play, and nothing more: the profile is
# a page, and whole rows cost three times as much on a long history. A rule that
# comes to need another column raises rather than lies, and one test per rule says
# so in CI. The last three only serve ``finished_at``.
SEASONAL_COLUMNS = (
    PlaybackSession.started_at,
    PlaybackSession.ended_at,
    PlaybackSession.completed_at,
    PlaybackSession.item_id,
    PlaybackSession.item_type,
    PlaybackSession.genres,
    PlaybackSession.item_name,
    PlaybackSession.session_key,
    PlaybackSession.runtime_ticks,
    PlaybackSession.duration_ticks,
    PlaybackSession.watched_seconds,
)


class SeasonalPlay(NamedTuple):
    """A title watched to the end, cut down to these columns: a rule asking for anything else raises."""

    started_at: datetime
    ended_at: datetime | None
    completed_at: datetime
    item_id: str
    item_type: str
    genres: str | None
    item_name: str
    length_ticks: int | None
    local_start: datetime


def _years_matching(
    achievement_id: str, plays: list[SeasonalPlay], titles: Mapping[str, Title], zone: tzinfo,
) -> list[int]:
    """The local years whose own plays satisfy the rule of this trophy.

    Asked one year at a time, so the answer is the trophy's own rule and not a
    second reading of it. Years are local, like the day the rule reads; a play
    begun on December 31 celebrates the year it ends in.
    """
    rule: Rule = RULES[achievement_id]
    by_year: dict[int, list[SeasonalPlay]] = defaultdict(list)
    for play in plays:
        moment = play.ended_at or play.completed_at if achievement_id == _NEW_YEAR else play.started_at
        by_year[(to_local(moment, zone) or moment).year].append(play)
    now = datetime.now(UTC)
    return sorted(
        year for year, year_plays in by_year.items()
        if (progress := rule.read(Player(now=now, zone=zone, plays=year_plays, titles=titles))) and progress.value
    )


async def _compute_seasonal_years(
    db: AsyncSession, user_id: int,
) -> dict[str, list[int]]:
    """For each dated secret, the years its own rule was satisfied on."""
    base_filter = await _build_playback_user_filter(db, user_id)
    if base_filter is None:
        return {}

    excl = await get_exclusion_filters(db)
    # The length of an imported title is what tells whether it was watched to the end.
    may_be_finished = or_(PlaybackSession.completed_at.is_not(None), PlaybackSession.runtime_ticks.is_not(None))
    rows = (await db.execute(
        select(*SEASONAL_COLUMNS).where(base_filter, may_be_finished, *excl)
    )).all()
    zone = await get_instance_zone(db)
    plays = [
        SeasonalPlay(
            started, to_utc(row.ended_at), finished, row.item_id, row.item_type, row.genres, row.item_name,
            row.duration_ticks or row.runtime_ticks, local_start,
        )
        for row in rows
        if (finished := finished_at(row)) and (started := to_utc(row.started_at))
        and (local_start := to_local(started, zone))
    ]
    titles = await load_titles(db, and_(base_filter, PlaybackSession.item_type == MOVIE))

    return {
        achievement_id: _years_matching(achievement_id, plays, titles, zone)
        for achievement_id in SEASONAL_IDS
    }
