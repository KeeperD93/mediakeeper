"""Unlock years of the dated secrets, for the year badges on the profile.

The years come from the rules of the trophies themselves. They used to come
from queries of their own, which read the day in the zone of the database
rather than the instance, and skipped the genre and the movie the rules ask
for: a badge could claim a year the trophy was never earned on, and miss the
year it was. One rule, one answer.
"""
from collections import defaultdict
from datetime import UTC, datetime, tzinfo
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.playback_stats import PlaybackSession
from services.instance_time import get_instance_zone, to_local
from services.portal.achievements_utils import _build_playback_user_filter
from services.portal.exclusions import get_exclusion_filters
from services.portal.trophy_rules import RULES, Player, Rule

# The dated secrets a year badge is shown under. Each one's id is also its
# condition_type, which is the key the rules are held by.
SEASONAL_IDS: tuple[str, ...] = (
    "secret_christmas",
    "secret_halloween",
    "secret_valentine",
    "secret_easter",
    "secret_newyear",
    "secret_summer",
    "secret_friday13",
)

# Everything these seven rules read of a play, and nothing more: the profile is
# a page, and whole rows cost three times as much on a long history (measured:
# 196 ms against 63 ms over twenty thousand plays). A rule that comes to need an
# eighth column raises rather than lies, and one test per rule says so in CI.
SEASONAL_COLUMNS = (
    PlaybackSession.started_at,
    PlaybackSession.item_type,
    PlaybackSession.genres,
    PlaybackSession.item_name,
)


class SeasonalPlay(NamedTuple):
    """A play cut down to these columns: a rule asking for anything else raises."""

    started_at: datetime
    item_type: str
    genres: str | None
    item_name: str
    local_start: datetime


def _years_matching(rule: Rule, plays: list[SeasonalPlay], zone: tzinfo) -> list[int]:
    """The local years whose own plays satisfy ``rule``.

    Asked one year at a time, so the answer is the trophy's own rule and not a
    second reading of it. Years are local, like the day the rule reads.
    """
    by_year: dict[int, list[SeasonalPlay]] = defaultdict(list)
    for play in plays:
        by_year[play.local_start.year].append(play)
    now = datetime.now(UTC)
    return sorted(
        year for year, year_plays in by_year.items()
        if rule.read(Player(now=now, zone=zone, plays=year_plays)).value
    )


async def _compute_seasonal_years(
    db: AsyncSession, user_id: int,
) -> dict[str, list[int]]:
    """For each dated secret, the years its own rule was satisfied on."""
    base_filter = await _build_playback_user_filter(db, user_id)
    if base_filter is None:
        return {}

    excl = await get_exclusion_filters(db)
    rows = (await db.execute(
        select(*SEASONAL_COLUMNS).where(base_filter, *excl)
    )).all()
    zone = await get_instance_zone(db)
    plays = [
        SeasonalPlay(started, row.item_type, row.genres, row.item_name, local_start)
        for row in rows
        if (started := to_utc(row.started_at)) and (local_start := to_local(started, zone))
    ]

    return {
        achievement_id: _years_matching(RULES[achievement_id], plays, zone)
        for achievement_id in SEASONAL_IDS
    }
