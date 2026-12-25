"""What every player of a recalculation is judged with, read once from one state of the database."""
from collections.abc import AsyncIterator, Collection, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import RECALC_AWAITED_KEY
from core.datetimes import to_utc
from models.library_title import LibraryTitle
from models.playback_stats import PlaybackPauseEvent, PlaybackSession
from models.portal.achievement import Achievement
from services.portal import watch_xp_recalc
from services.portal._leaderboard_helpers import excluded_from_leaderboard
from services.portal.achievement_defs_constants import PLACEHOLDER_IDS
from services.portal.achievements_required import load_lacking, load_ranked_players
from services.portal.erased_plays import load_erasures
from services.portal.trophy_rules import RULES, Shared, rule_key
from services.portal.watch_xp_recalc import Rankings
from services.portal.xp import ACTIVITY_XP_ACTIONS, WATCH_XP_ACTIONS
from services.portal.zone_correction import (
    load_admin_gifts,
    load_zone_moved_at,
    load_zone_saved_at,
)
from services.settings import get_setting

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
    # The finished months, ranked on the XP of today, then on the one made again.
    former_months: Rankings
    months: Rankings
    unranked: frozenset[int]
    # Whom the ranking shows once the XP is made again, and what the installation has nothing of.
    ranked: frozenset[int]
    lacking: frozenset[str]
    # What an admin gave by hand, or means to leave: ``(user_id, trophy)``.
    gifts: frozenset[tuple[int, str]]
    erased: Mapping[int, datetime]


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


async def build_context(db: AsyncSession, as_of: datetime, keep: Collection[tuple[int, str]] = ()) -> Context:
    watched_by = await watch_xp_recalc.build_context(db, as_of)
    watch_xp = await watch_xp_recalc.plan_all(db, watched_by)
    former_months, months = await watch_xp_recalc.months_twice(db, watched_by, watch_xp)
    direct, standing = await _trophies(db)
    erased = await load_erasures(db)
    return Context(
        as_of=as_of, shared=Shared(db), past=await _load_past(db, max(erased.values(), default=None)), direct=direct, standing=standing,
        watch_xp=watch_xp, watched_by=watched_by, former_months=former_months, months=months,
        unranked=frozenset(await excluded_from_leaderboard(db)), ranked=await _ranked_after(db, watch_xp),
        lacking=await load_lacking(db), gifts=await load_admin_gifts(db) | frozenset(keep), erased=erased,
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


async def _load_past(db: AsyncSession, erased_at: datetime | None) -> Past:
    awaited_since = await get_setting(db, RECALC_AWAITED_KEY)
    return Past(
        updated_at=datetime.fromisoformat(awaited_since) if awaited_since else None,
        zone_saved_at=await load_zone_saved_at(db),
        zone_moved_at=await load_zone_moved_at(db),
        first_pause=to_utc(await db.scalar(select(func.min(PlaybackPauseEvent.pause_started_at)))),
        first_measure=to_utc(await db.scalar(select(func.min(PlaybackSession.started_at)).where(PlaybackSession.measured.is_(True)))),
        first_reading=to_utc(await db.scalar(select(func.min(LibraryTitle.arrived_at)))),
        erased_at=erased_at,
    )


async def _ranked_after(db: AsyncSession, watch_xp: watch_xp_recalc.Plan) -> frozenset[int]:
    """Whom the ranking shows on the XP made again: a title paid by mistake ranks nobody any more."""
    others = [action for action in ACTIVITY_XP_ACTIONS if action not in WATCH_XP_ACTIONS.values()]
    paid = {player.user_id for player in watch_xp.players if player.kept or player.inserted}
    return await load_ranked_players(db, others) | (await load_ranked_players(db, None) & paid)
