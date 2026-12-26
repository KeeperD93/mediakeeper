"""The bell notifications of a member's own progression.

One home for the family, so the systems that know the event — the trophy
runner, the XP ledger — hand it over in a line and hold no knowledge of what a
notification looks like.
"""
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from constants.leaderboard import LeaderboardPeriod
from constants.notifications import (
    LEADERBOARD_RECAP_MONTH_SETTING,
    LEADERBOARD_TOP3_UNTOLD_SETTING,
    NOTIF_ACHIEVEMENT_UNLOCKED,
    NOTIF_LEADERBOARD_MONTH,
    NOTIF_LEADERBOARD_TOP3,
    NOTIF_LEVEL_UP,
    NOTIF_STREAK_AT_RISK,
    NOTIF_XP_BOOST_STARTED,
)
from core.datetimes import assume_utc
from core.instance_role import unattended_work
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.portal.xp_boost import XpBoostEvent
from models.user import User
from services.instance_time import get_instance_zone
from services.portal import notifications as notifs
from services.portal._leaderboard_helpers import (
    activity_xp_by_user,
    excluded_from_leaderboard,
)
from services.portal._leaderboard_periods import period_bounds
from services.portal.achievements_utils import _build_playback_user_filter
from services.portal.exclusions import get_exclusion_filters
from services.portal.play_streak import current_streak
from services.portal.streak_pauses import load_paused_days
from services.portal.watch_days import load_watch_days
from services.portal.xp import EARNING_ACCOUNT
from services.portal.xp_boost import paying_boosts
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.portal.progress_notifications")


async def notify_unlocks(
    db: AsyncSession,
    user_id: int,
    ua_map: dict[str, UserAchievement],
    names: dict[str, str],
) -> int:
    """Tell this member about every trophy of theirs the bell has not seen yet.

    Read from the rows, not from what the run just granted: a run that breaks
    after an unlock would otherwise leave that trophy announced to nobody, the
    next run no longer seeing it as new. ``notified`` is what the bell has
    already said, so the catch-up happens on its own and nothing is said twice:
    the mark is taken before speaking, so of two checks that cross only one speaks.

    ``names`` holds the i18n key of every trophy in the catalogue: a row cannot
    point at one that left it, the database deleting those rows along with it.

    Nobody asks for a trophy, and opening a page is enough to win one: a test
    instance keeps it on the bell.
    """
    told = 0
    # In one order for everybody, ``unlock_window`` included: whoever wants the same rows queues
    # up, never deadlocks. By number: names sort differently from one database to another.
    for row in sorted(ua_map.values(), key=lambda ua: ua.id):
        if not row.unlocked or row.notified or not await _take_mark(db, row):
            continue
        with unattended_work():
            on_the_bell = await notifs.create(
                db,
                user_id,
                NOTIF_ACHIEVEMENT_UNLOCKED,
                {"name_key": names[row.achievement_id]},
            )
        # One choice for both: whoever wants no news of trophies gets no window either.
        row.window_due = on_the_bell is not None
        told += 1
    return told


async def _take_mark(db: AsyncSession, row: UserAchievement) -> bool:
    """``False`` when, since the row was read, another check told of this trophy or an admin
    took it back."""
    taken = await db.execute(
        update(UserAchievement)
        .where(
            UserAchievement.id == row.id,
            UserAchievement.unlocked.is_(True),
            UserAchievement.notified.is_(False),
        )
        .values(notified=True)
        .execution_options(synchronize_session=False)
    )
    if not taken.rowcount:
        return False
    set_committed_value(row, "notified", True)
    return True


async def notify_level_up(db: AsyncSession, user_id: int, level: int) -> None:
    """Tell this member they reached a new level: like a trophy, nobody asks for
    one, and the first visit of the day can bring it."""
    with unattended_work():
        await notifs.create(db, user_id, NOTIF_LEVEL_UP, {"level": level})


async def _earning_members(db: AsyncSession) -> list[int]:
    """Every account a boost is worth telling: the ones that may earn XP."""
    rows = await db.execute(
        select(UserProfile.user_id)
        .join(User, User.id == UserProfile.user_id)
        .where(EARNING_ACCOUNT)
        .order_by(UserProfile.user_id)
    )
    return [user_id for (user_id,) in rows.all()]


async def announce_started_boosts(db: AsyncSession) -> int:
    """Tell the members about every boost whose window has just opened.

    ``announced_at`` is what keeps the next pass quiet: the window stays open
    for days, and the boost is news only once. A boost whose window closed
    before anyone looked is left alone — announcing it would say a bonus is
    running when it is over. So is one that pays nothing: not marked either, it
    is announced the day the admin gives it something to pay.
    """
    now = datetime.now(timezone.utc)
    boosts = (
        await db.execute(
            select(XpBoostEvent).where(
                XpBoostEvent.enabled.is_(True),
                XpBoostEvent.announced_at.is_(None),
                XpBoostEvent.starts_at <= now,
                XpBoostEvent.ends_at >= now,
            )
        )
    ).scalars().all()
    boosts = [boost for boost, _, _ in await paying_boosts(db, boosts)]
    if not boosts:
        return 0

    members = await _earning_members(db)
    told = 0
    reached = 0
    for boost in boosts:
        if members:
            reached += await notifs.create_many(
                db,
                members,
                NOTIF_XP_BOOST_STARTED,
                {
                    "name": boost.name,
                    "multiplier": boost.multiplier,
                    "ends_at": assume_utc(boost.ends_at).isoformat(),
                },
            )
        # Marked even when nobody could be told: the window is open, and the
        # boost stops being news whether or not anybody was there to hear it.
        boost.announced_at = now
        told += 1
    await db.commit()
    logger.info("[PROGRESS] %d boost(s) announced to %d reader(s)", told, reached)
    return told


# How many of the month's ranking hear about it as they climb in.
TOP_RANKS = 3


async def _month_bounds(db: AsyncSession):
    """Where this month starts and where the one before it did, in the instance's own clock."""
    return period_bounds(LeaderboardPeriod.MONTH, datetime.now(await get_instance_zone(db)))


async def _top3(db: AsyncSession) -> list[int]:
    """Who stands there this month, the first one first."""
    bounds = await _month_bounds(db)
    ranking = await activity_xp_by_user(db, await excluded_from_leaderboard(db), bounds.start)
    return [user_id for user_id, _xp in ranking[:TOP_RANKS]]


async def _untold(db: AsyncSession) -> tuple[str, list[int]]:
    """This month, and whom ``nobody_told_of_the_top3`` left out of its news."""
    month = datetime.now(await get_instance_zone(db)).strftime("%Y-%m")
    kept = json.loads(await get_setting(db, LEADERBOARD_TOP3_UNTOLD_SETTING) or "{}")
    return month, kept["members"] if kept.get("month") == month else []


@asynccontextmanager
async def nobody_told_of_the_top3(db: AsyncSession) -> AsyncIterator[None]:
    """Around what makes the XP of everybody again: whoever it brings into the top three did nothing for it, and
    hears nothing of it this month. In the transaction of the caller."""
    before = await _top3(db)
    yield
    if entered := [user_id for user_id in await _top3(db) if user_id not in before]:
        month, members = await _untold(db)
        kept = {"month": month, "members": sorted({*members, *entered})}
        await set_setting(db, LEADERBOARD_TOP3_UNTOLD_SETTING, json.dumps(kept), commit=False)


async def announce_top3_entries(db: AsyncSession) -> int:
    """Tell whoever stands in the month's top three and has not heard it yet.

    Once a month and no more: a member who climbs in, drops out and climbs
    back is not told again, the news being that they made it at all.
    """
    bounds, (_, untold) = await _month_bounds(db), await _untold(db)
    told = 0
    for rank, user_id in enumerate(await _top3(db), start=1):
        if user_id in untold or await notifs.told_since(db, user_id, NOTIF_LEADERBOARD_TOP3, bounds.start):
            continue
        if await notifs.create(db, user_id, NOTIF_LEADERBOARD_TOP3, {"rank": rank}):
            told += 1
    if told:
        await db.commit()
    return told


async def announce_month_recap(db: AsyncSession) -> int:
    """At the turn of the month, tell every ranked member where they finished.

    The month a recap last went out for is kept, so an instance that was down
    on the first of the month still sends it when it comes back, and sends it
    once. An instance that never sent one takes the month then closing as done:
    nobody is handed a recap of a month they were never ranked in.

    That one stored month is the whole guard: the sweep reads it before it
    ranks anybody, so an hour that has nothing to say costs a single query, and
    the writes ride on one transaction with it — a sweep that breaks halfway
    leaves neither the notifications nor the month behind.
    """
    bounds = await _month_bounds(db)
    closed = bounds.previous_start
    # Named on the clock it was cut on: in UTC, a zone saved later would give it another name.
    tag = closed.astimezone(await get_instance_zone(db)).strftime("%Y-%m")
    stored = await get_setting(db, LEADERBOARD_RECAP_MONTH_SETTING)
    if not stored:
        await set_setting(db, LEADERBOARD_RECAP_MONTH_SETTING, tag)
        return 0
    if stored >= tag:
        return 0

    ranking = await activity_xp_by_user(
        db, await excluded_from_leaderboard(db), closed, bounds.start
    )
    told = 0
    for rank, (user_id, total_xp) in enumerate(ranking, start=1):
        if await notifs.create(
            db,
            user_id,
            NOTIF_LEADERBOARD_MONTH,
            {"rank": rank, "xp": int(total_xp or 0)},
        ):
            told += 1
    # Marked whatever the ranking held: an empty month is a month gone by.
    await set_setting(db, LEADERBOARD_RECAP_MONTH_SETTING, tag)
    await db.commit()
    return told


# From what hour of the instance's evening a run of days is worth saving, and
# how long a run has to be before its owner is told it is at stake.
STREAK_WARNING_HOUR = 20
STREAK_WARNING_FLOOR = 3


async def warn_streaks_about_to_break(db: AsyncSession) -> int:
    """Tell whoever has a run of days going and nothing watched today yet.

    Held until the evening of the instance's own clock: a run breaks at
    midnight, and there is no point saying so at dawn, nor waking anybody at
    two. Once a day per member, so the pass that runs every hour after that
    adds nothing. A pass that only gets to run late still warns — late is
    better than never, the run being lost either way at midnight.
    """
    zone = await get_instance_zone(db)
    now_local = datetime.now(zone)
    if now_local.hour < STREAK_WARNING_HOUR:
        return 0
    today = now_local.date()
    since = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    midnight = since + timedelta(days=1)
    excluded = await get_exclusion_filters(db)
    paused = await load_paused_days(db)

    told = 0
    for user_id in await _earning_members(db):
        played = await _build_playback_user_filter(db, user_id)
        if played is None:
            continue
        days = await load_watch_days(db, (played, *excluded), zone)
        if today in days:
            continue
        run = current_streak(days, today, paused)
        if run < STREAK_WARNING_FLOOR:
            continue
        if await notifs.told_since(db, user_id, NOTIF_STREAK_AT_RISK, since):
            continue
        payload = {"days": run, "until": midnight.isoformat()}
        if await notifs.create(db, user_id, NOTIF_STREAK_AT_RISK, payload):
            told += 1
    if told:
        await db.commit()
    return told
