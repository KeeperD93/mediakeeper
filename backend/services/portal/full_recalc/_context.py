"""What every player of a recalculation is judged with, read once from one state of the database."""
from collections.abc import AsyncIterator, Collection, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import HISTORY_IMPORTED_KEY, RECALC_AWAITED_KEY
from core.datetimes import to_utc
from models.library_title import LibraryTitle
from models.playback_stats import PlaybackCompletion, PlaybackPauseEvent
from models.portal.achievement import Achievement
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import INSTANCE_TIMEZONE_KEY
from services.portal import watch_xp_recalc
from services.portal.achievement_defs_constants import PLACEHOLDER_IDS
from services.portal.achievements_required import load_lacking, load_ranked_players
from services.portal.erased_plays import load_erasures, load_measured_since
from services.portal.exclusions import is_excluded
from services.portal.streak_pauses import load_days_paused_once
from services.portal.trophy_rules import RULES, Shared, load_lost_gains, rule_key
from services.portal.watch_xp_recalc import Rankings
from services.portal.xp import ACTIVITY_XP_ACTIONS, WATCH_XP_ACTIONS
from services.portal.zone_correction import (
    load_admin_gifts,
    load_zone_saved_at,
    load_zones_left,
)
from services.settings import get_setting

from ._journal import Review, load_review
from ._judge import Past, Trophy
from ._policy import STANDING


@dataclass(frozen=True)
class Context:
    as_of: datetime
    shared: Shared
    past: Past
    # Judged on what the player did, then on the others and on the level.
    direct: tuple[Trophy, ...]
    standing: tuple[Trophy, ...]
    # The watch XP made again, for everybody, and the accounts it is about: those of the whole recalculation.
    watch_xp: watch_xp_recalc.Plan
    watched_by: watch_xp_recalc.Context
    # The finished months, ranked on the XP made again.
    months: Rankings
    # Whom the ranking shows once the XP is made again, and what the installation has nothing of.
    ranked: frozenset[int]
    lacking: frozenset[str]
    # The films and episodes somebody finished that the admin left out of the statistics, by id.
    left_out: frozenset[str]
    # What an admin gave by hand, or means to leave: ``(user_id, trophy)``.
    gifts: frozenset[tuple[int, str]]
    # When plays of each account were last erased, and under ``None`` those nobody here had.
    erased: Mapping[int | None, datetime]
    paused_once: frozenset[date]
    # What the recalculations so far have left to do.
    review: Review
    # What the rows of watch XP name whose play is gone, whoever they paid.
    lost: frozenset[str]

    def past_of(self, user_id: int) -> Past:
        return replace(self.past, left=self.review.left_of(user_id))


@asynccontextmanager
async def one_state(db: AsyncSession) -> AsyncIterator[None]:
    """The database as it is now, however long the reading takes, and nothing written to it."""
    await db.commit()  # what was read so far: this must come first
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    try:
        yield
    finally:
        await db.rollback()


async def build_context(db: AsyncSession, as_of: datetime) -> Context:
    watched_by = await watch_xp_recalc.build_context(db, as_of)
    # Whoever watches for the first time gets an account at once: nothing of theirs is to be made again.
    aside = frozenset(await db.scalars(
        select(User.id).join(UserProfile, UserProfile.user_id == User.id).where(or_(UserProfile.deleted_at.is_not(None), User.created_at > as_of))
    ))
    watched_by = replace(watched_by, scope={user_id: emby_id for user_id, emby_id in watched_by.scope.items() if user_id not in aside})
    watch_xp = await watch_xp_recalc.plan_all(db, watched_by)
    _, months = await watch_xp_recalc.months_twice(db, watched_by, watch_xp)
    direct, standing = await _trophies(db)
    erased, review, shared = await load_erasures(db), await load_review(db), Shared(db)
    return Context(
        as_of=as_of, shared=shared, past=await _load_past(db, as_of, review, max(erased.values(), default=None)), direct=direct, standing=standing,
        watch_xp=watch_xp, watched_by=watched_by, months=months, ranked=await _ranked_after(db, watch_xp, as_of),
        lacking=await load_lacking(db), left_out=await _left_out(db, watched_by.exclusions), gifts=await load_admin_gifts(db), erased=erased,
        paused_once=await load_days_paused_once(db), review=review, lost=await load_lost_gains(shared),
    )


async def _trophies(db: AsyncSession) -> tuple[tuple[Trophy, ...], tuple[Trophy, ...]]:
    trophies = [
        Trophy(row.id, rule, row.threshold, row.xp_reward) for row in await db.execute(
            select(Achievement.id, Achievement.condition_type, Achievement.threshold, Achievement.xp_reward).order_by(Achievement.id)
        ) if (rule := rule_key(row.id, row.condition_type)) and row.id not in PLACEHOLDER_IDS
    ]
    in_order = sorted(trophies, key=lambda trophy: list(RULES).index(trophy.rule))
    return (
        tuple(trophy for trophy in in_order if trophy.rule not in STANDING),
        tuple(trophy for trophy in in_order if trophy.rule in STANDING),
    )


async def _left_out(db: AsyncSession, exclusions: Collection[dict]) -> frozenset[str]:
    if not exclusions:
        return frozenset()
    titles = await db.execute(select(PlaybackCompletion.item_id, PlaybackCompletion.item_name).distinct())
    return frozenset(title.item_id for title in titles if is_excluded(title.item_name, [*exclusions]))


async def _load_past(db: AsyncSession, as_of: datetime, review: Review, erased_at: datetime | None) -> Past:
    awaited_since, zone = await get_setting(db, RECALC_AWAITED_KEY), await get_setting(db, INSTANCE_TIMEZONE_KEY)
    imported_since = await get_setting(db, HISTORY_IMPORTED_KEY)
    return Past(
        # Lifted by the first one, the mark is in the journal for what that one left.
        updated_at=review.awaited_since or (datetime.fromisoformat(awaited_since) if awaited_since else None),
        imported_at=datetime.fromisoformat(imported_since) if imported_since else None,
        zone_saved_at=await load_zone_saved_at(db),
        zone=zone,
        zones_left=await load_zones_left(db, zone, as_of),
        first_pause=to_utc(await db.scalar(select(func.min(PlaybackPauseEvent.pause_started_at)))),
        first_measure=await load_measured_since(db),
        first_reading=to_utc(await db.scalar(select(func.min(LibraryTitle.arrived_at)))),
        erased_at=erased_at,
    )


async def _ranked_after(db: AsyncSession, watch_xp: watch_xp_recalc.Plan, as_of: datetime) -> frozenset[int]:
    """Whom the ranking showed on the XP made again: a title paid by mistake ranks nobody any more."""
    others = [action for action in ACTIVITY_XP_ACTIONS if action not in WATCH_XP_ACTIONS.values()]
    paid = {player.user_id for player in watch_xp.players if any(row.at <= as_of for row in (*player.kept, *player.inserted))}
    return await load_ranked_players(db, others, until=as_of) | (await load_ranked_players(db, None) & paid)
