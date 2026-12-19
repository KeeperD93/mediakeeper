"""Unlock years of the dated secrets, for the year badges on the profile.

The years come from the rules of the trophies themselves. They used to come
from queries of their own, which read the day in the zone of the database
rather than the instance, and skipped the genre and the movie the rules ask
for: a badge could claim a year the trophy was never earned on, and miss the
year it was. One rule, one answer.
"""
from collections import defaultdict
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackSession
from services.instance_time import get_instance_zone
from services.portal.achievements_local_time import (
    LOCAL_TIME_RULES,
    LocalPlay,
    local_plays,
)
from services.portal.achievements_utils import _build_playback_user_filter
from services.portal.exclusions import get_exclusion_filters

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


def _years_matching(
    rule: Callable[[list[LocalPlay]], int], plays: list[LocalPlay],
) -> list[int]:
    """The local years whose own plays satisfy ``rule``.

    Asked one year at a time, so the answer is the trophy's own rule and not a
    second reading of it. Years are local, like the day the rule reads.
    """
    by_year: dict[int, list[LocalPlay]] = defaultdict(list)
    for play in plays:
        by_year[play.at.year].append(play)
    return sorted(year for year, year_plays in by_year.items() if rule(year_plays))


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
    plays = local_plays(rows, await get_instance_zone(db))

    return {
        achievement_id: _years_matching(LOCAL_TIME_RULES[achievement_id], plays)
        for achievement_id in SEASONAL_IDS
    }
