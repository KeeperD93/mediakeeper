"""Achievement pass for the rules that read the local clock of the instance."""
from datetime import UTC, datetime, tzinfo
from functools import partial

from sqlalchemy.ext.asyncio import AsyncSession

from models.playback_stats import PlaybackSession
from models.portal.achievement import Achievement
from services.instance_time import to_local, zone_is_chosen
from services.portal.achievements_local_time import (
    GOURMET,
    LOCAL_TIME_RULES,
    gourmet,
    local_plays,
    new_year_rows,
)
from services.portal.achievements_utils import update_progress
from services.portal.play_streak import current_streak, longest_streak
from services.portal.playback_overlap import (
    find_concurrent_other_player_session,
    has_distinct_player_universe,
)
from services.portal.streak_pauses import load_paused_days
from services.portal.watch_days import watch_days

STREAK = "streak_days"
LONELY = "secret_lonely"
LOCAL_TIME_CONDITIONS = (*LOCAL_TIME_RULES, STREAK, GOURMET, LONELY)
# Faithful still counts the days a play started on, until its own rule comes.
START_DAY_STREAKS = frozenset({"secret_dedication"})


async def _is_lonely(db: AsyncSession, played, rows: list[PlaybackSession]) -> bool:
    """A new year session no other player was watching during. Needs a second player at all.

    "Another player" is ``played`` negated, not merely another Emby id: a profile
    sharing the id was somebody else watching, so it has to break the solitude.
    ``played`` is ``None`` only for a player with no account at all, and nothing
    then read a row for them, so ``rows`` is empty and returns before the negation.
    """
    if not rows or not await has_distinct_player_universe(db):
        return False
    for row in rows:
        if not await find_concurrent_other_player_session(
            db, played, started_at=row.started_at, ended_at=row.ended_at,
        ):
            return True
    return False


async def check_local_time(
    db: AsyncSession,
    by_type: dict[str, list[Achievement]],
    user_id: int,
    ua_map: dict,
    unlocked_ids: set[str],
    rows: list[PlaybackSession],
    zone: tzinfo,
    unlocks: list[dict],
    user_filter,
) -> None:
    """Run every rule on the clock of ``zone``. Appends each new unlock to ``unlocks``."""

    async def _apply(ach: Achievement, value: int) -> None:
        if ach.id in unlocked_ids:
            return
        unlock = await update_progress(db, user_id, ach.id, new_value=value, ua_map=ua_map)
        if unlock:
            unlocks.append(unlock)

    plays = local_plays(rows, zone)
    paused = await load_paused_days(db)
    rules = {**LOCAL_TIME_RULES, GOURMET: partial(gourmet, paused=paused)}
    for condition, rule in rules.items():
        if condition in by_type:
            value = rule(plays)
            for ach in by_type[condition]:
                await _apply(ach, value)

    # Once a zone is chosen, a tier reached by a past run is earned; the others show the run
    # in progress. Before that nothing changes: a tier is final, and these are not its days.
    if STREAK in by_type:
        today = to_local(datetime.now(UTC), zone).date()
        started = {play.at.date() for play in plays}
        watched = watch_days(rows, zone)
        for ach in by_type[STREAK]:
            days = started if ach.id in START_DAY_STREAKS else watched
            current = current_streak(days, today, paused)
            past = (day for day in days if day <= today)
            longest = longest_streak(past, paused) if zone_is_chosen(zone) else 0
            await _apply(ach, longest if longest >= ach.threshold else current)

    if LONELY in by_type:
        value = int(await _is_lonely(db, user_filter, new_year_rows(plays)))
        for ach in by_type[LONELY]:
            await _apply(ach, value)
