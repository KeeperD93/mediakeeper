"""The whole plan of a recalculation: what each player is given, loses and keeps, worked out without writing
anything. Simulating shows it, applying writes it.

In this order: what was lost since, read before any XP moves; the watch XP due; the finished months, ranked
with it; each trophy on its own rule; then those earned by holding others, on what is left; and
what the player wears, once, on the whole of it.
"""
import hashlib
import logging
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import KeptBecause
from core.datetimes import to_utc
from models.portal.achievement import UserAchievement
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from services.portal import watch_xp_recalc
from services.portal.achievements_required import required_of
from services.portal.monthly_ranking import podiums_of
from services.portal.profile_decorations import stale_decoration_updates
from services.portal.trophy_rules import EPISODE, RULES, Play, Player, load_player
from services.portal.trophy_rules._counters import EVENINGS, load_evenings_in_doubt
from services.portal.trophy_rules._play import is_playing, may_be_open, plain_name
from services.portal.xp import (
    ACHIEVEMENT_XP_ACTION,
    MIN_LEVEL,
    achievement_xp_reference,
)

from ._careful import Careful, Doubts
from ._context import Context, build_context, one_state
from ._judge import (
    Holder,
    InQuestion,
    NotTold,
    Outcome,
    Past,
    Trophy,
    below_what_stays,
    judge,
    left_alone,
    settle,
)
from ._outcome import Given, Kept, PlayerPlan, Redated, Taken
from ._standing import Before, standing

logger = logging.getLogger("mediakeeper.portal.full_recalc")

# Theirs falls on its own: a run is over, the chat erases its old messages.
_FALLS_BACK = frozenset({"streak_days", "secret_gourmet", "chat_messages"})


@dataclass(frozen=True)
class Plan:
    as_of: datetime
    players: tuple[PlayerPlan, ...]
    # Those whose plan broke: nothing is to be written for them.
    failed: tuple[int, ...]
    fingerprint: str
    # Of what was asked to be left, what would have gone: ``(user_id, trophy)``.
    spared: tuple[tuple[int, str], ...] = ()


async def plan_all(
    db: AsyncSession, as_of: datetime | None = None, *, keep: Collection[tuple[int, str]] = (),
    progress: Callable[[int, int], None] = lambda done, total: None,
) -> Plan:
    """The plan of every account linked to the media server, switched off included, deleted aside, on one state of the
    database. ``keep``: the trophies an admin means to leave, ``(user_id, trophy)``, that the fingerprint knows nothing
    of. ``progress`` is told how many players are done, out of how many. One whose plan breaks stops nobody; a
    database that is lost does."""
    async with one_state(db):
        ctx = await build_context(db, as_of or datetime.now(UTC))
        plans, everybody = {}, sorted(ctx.watched_by.scope)
        for done, user_id in enumerate(everybody, 1):
            plans[user_id] = await _plan_or_none(db, ctx, user_id)
            progress(done, len(everybody))
        seen = fingerprint(ctx, [plan for plan in plans.values() if plan])
        spared = {(plan.user_id, one.achievement_id) for plan in plans.values() if plan for one in plan.taken}.intersection(keep)
        # What one keeps changes nothing for the others: they are not planned again.
        with_gifts = replace(ctx, gifts=ctx.gifts | spared)
        for user_id in {user_id for user_id, _ in spared}:
            plans[user_id] = await _plan_or_none(db, with_gifts, user_id)
        return Plan(
            ctx.as_of, tuple(plan for plan in plans.values() if plan), tuple(user_id for user_id, plan in plans.items() if plan is None),
            seen, tuple(sorted(spared)),
        )


async def _plan_or_none(db: AsyncSession, ctx: Context, user_id: int) -> PlayerPlan | None:
    try:
        async with db.begin_nested():
            return await plan_player(db, ctx, user_id)
    except Exception:
        logger.exception("[FULL_RECALC] planning failed for player %s", user_id)
        await db.execute(select(1))  # raises when the database is gone: nobody else can be read, and that is no plan
        return None


async def plan_player(db: AsyncSession, ctx: Context, user_id: int) -> PlayerPlan:
    loaded = await load_player(db, user_id, RULES, now=ctx.as_of, dated=True, shared=ctx.shared)
    if loaded is None:
        raise LookupError(f"account {user_id} has no play of its own")
    profile = (await db.execute(select(
        UserProfile.xp, UserProfile.level, UserProfile.selected_title, UserProfile.avatar_effect, UserProfile.selected_badges,
    ).where(UserProfile.user_id == user_id))).one()
    trophies = (await db.execute(
        select(UserAchievement.achievement_id, UserAchievement.unlocked, UserAchievement.unlocked_at, UserAchievement.progress)
        .where(UserAchievement.user_id == user_id)
    )).all()
    ledger = (await db.execute(
        select(XpLedger.id, XpLedger.action, XpLedger.reference, XpLedger.xp, XpLedger.created_at).where(XpLedger.user_id == user_id)
    )).all()
    held = {row.achievement_id: to_utc(row.unlocked_at) for row in trophies if row.unlocked}
    names = {achievement_xp_reference(trophy.id): trophy.id for trophy in (*ctx.direct, *ctx.standing)}
    stood = replace(_as_it_stood(loaded, ctx.as_of), podiums=podiums_of(user_id, ctx.months))
    holder = Holder(
        user_id=user_id,
        player=_without_what_plays(stood),
        held=held,
        paid={names[row.reference]: row.xp for row in ledger if row.action == ACHIEVEMENT_XP_ACTION and row.reference in names},
        gifts=frozenset(trophy_id for trophy_id in held if (user_id, trophy_id) in ctx.gifts),
        won_with={row.achievement_id: row.progress for row in trophies if row.unlocked},
        erased_at=ctx.erased.get(user_id),
    )
    shown = {row.achievement_id: row.progress for row in trophies if not row.unlocked}
    lately = holder if len(holder.player.plays) == len(stood.plays) else replace(holder, player=stood, _answers={})
    past = ctx.past_of(user_id)
    judged = await _judge_the_direct(db, ctx, past, holder, lately, loaded, shown)
    watch = next((player for player in ctx.watch_xp.players if player.user_id == user_id), None)
    plan = PlayerPlan(
        user_id=user_id, xp=profile.xp or 0, level=profile.level or MIN_LEVEL,
        not_reviewed=tuple(judged.not_reviewed), lower=judged.lower, series_to_find=_series_to_find(holder.player),
        watch=watch, last_traces=tuple(row for row in watch.deleted if row.reference in ctx.lost) if watch else (),
    )
    plan = replace(plan, **_sorted_out(judged.outcomes))
    last = standing(ctx.standing, holder, past, _before(ctx, holder, plan, ledger), ctx.as_of)
    plan = replace(plan, **_sorted_out([*judged.outcomes, *last]))
    left = held.keys() - {one.achievement_id for one in plan.taken} | {one.achievement_id for one in plan.given}
    return replace(plan, decorations=stale_decoration_updates(profile, set(left)))


def _as_it_stood(player: Player, as_of: datetime) -> Player:
    """What began since is not there yet, and what may have been open is running: asked again about one moment,
    the plan is the same. The others are read so (``trophy_rules._rows.load_everybody``)."""
    def then(play: Play) -> Play:
        if play.ended_at is None or not may_be_open(play.ended_at, as_of):
            return play
        return play._replace(ended_at=None, completed_at=play.completed_at if play.completed_at and play.completed_at <= as_of else None)

    return replace(
        player, plays=[then(play) for play in player.plays if play.started_at is None or play.started_at <= as_of],
        breaks=[one for one in player.breaks if one.resumed_at <= as_of],
    )


def _without_what_plays(player: Player) -> Player:
    """It gives nothing yet, and the check that follows its end will see to it."""
    return replace(player, plays=[play for play in player.plays if not is_playing(play.started_at, play.ended_at, player.now)])


@dataclass
class _Judged:
    outcomes: list[Outcome]
    not_reviewed: list[str]
    lower: dict[str, tuple[int, int]]


async def _judge_the_direct(
    db: AsyncSession, ctx: Context, past: Past, holder: Holder, lately: Holder, loaded: Player, shown: dict[str, int],
) -> _Judged:
    """``lately``: the same player with what may still play, that the checks have counted already when it does not."""
    found = _Judged([], [], {})
    in_question: list[InQuestion] = []
    for trophy in ctx.direct:
        try:
            outcome = judge(trophy, holder, past)
        except NotTold:
            if trophy.id in holder.held:
                reason = left_alone(trophy, holder, past)
                found.outcomes.append(Kept(trophy.id, reason)) if reason else found.not_reviewed.append(trophy.id)
            continue
        if isinstance(outcome, InQuestion):
            in_question.append(outcome)
        elif outcome:
            if not (isinstance(outcome, Kept) and _reached(lately, trophy) >= trophy.threshold):
                found.outcomes.append(outcome)
        elif trophy.id in shown and trophy.rule not in _FALLS_BACK and (reached := _reached(lately, trophy)) < shown[trophy.id]:
            found.lower[trophy.id] = shown[trophy.id], reached
    if in_question:
        found.outcomes += await _settle(db, ctx, holder, loaded, in_question)
    staying = holder.held.keys() - {one.achievement_id for one in found.outcomes if isinstance(one, Taken)}
    below = below_what_stays(ctx.direct, staying)
    found.outcomes = [
        Kept(one.achievement_id, KeptBecause.A_HIGHER_TIER_STAYS) if isinstance(one, Taken) and one.achievement_id in below else one
        for one in found.outcomes
    ]
    return found


def _reached(holder: Holder, trophy: Trophy) -> int:
    progress = holder.answer(trophy.rule)
    return progress.toward(trophy.threshold) if progress else 0


async def _settle(
    db: AsyncSession, ctx: Context, holder: Holder, loaded: Player, in_question: list[InQuestion],
) -> list[Outcome]:
    rules = {question.trophy.rule for question in in_question}
    every_title = await load_player(db, holder.user_id, rules, now=ctx.as_of, every_title=True, shared=ctx.shared) or loaded
    doubts = Doubts(
        left_out=frozenset(play.session_key for play in every_title.plays) - {play.session_key for play in loaded.plays},
        others=loaded.others if len(loaded.others.plays) < len(every_title.others.plays) else None,
        evenings=await load_evenings_in_doubt(db, holder.user_id) if EVENINGS in rules else 0,
        first_reading=ctx.past.first_reading, paused_once=ctx.paused_once,
    )
    careful = Careful(_as_it_stood(every_title, ctx.as_of), doubts)
    return [settle(question, holder, careful) for question in in_question]


def _sorted_out(outcomes: Collection[Outcome]) -> dict[str, tuple]:
    return {
        name: tuple(one for one in outcomes if isinstance(one, kind))
        for name, kind in (("given", Given), ("redated", Redated), ("taken", Taken), ("kept", Kept))
    }


def _before(ctx: Context, holder: Holder, plan: PlayerPlan, ledger: Collection) -> Before:
    """What the direct trophies leave: ``plan`` holds nothing of the standing ones yet."""
    given, redated = ({one.achievement_id: one for one in some} for some in (plan.given, plan.redated))
    taken = {one.achievement_id for one in plan.taken}
    standing_ones = {trophy.id for trophy in ctx.standing} & holder.held.keys()
    held = {
        trophy_id: redated[trophy_id].at if trophy_id in redated else at
        for trophy_id, at in holder.held.items() if trophy_id not in taken | standing_ones
    } | {trophy_id: one.at for trophy_id, one in given.items()}
    moved = {achievement_xp_reference(trophy_id) for trophy_id in taken | standing_ones | redated.keys()}
    deleted = {row.id for row in plan.watch.deleted} if plan.watch else set()
    left = [
        (at, row.xp) for row in ledger
        if row.id not in deleted and not (row.action == ACHIEVEMENT_XP_ACTION and row.reference in moved) and (at := to_utc(row.created_at))
    ] + [(row.at, row.xp) for row in (plan.watch.inserted if plan.watch else ())]
    # What was earned since the moment asked about stays theirs, and makes no level of that moment.
    since = sum(xp for at, xp in left if at > ctx.as_of)
    gains = [(at, xp) for at, xp in left if at <= ctx.as_of]
    gains += [(one.at or ctx.as_of, one.xp) for one in plan.given]
    gains += [
        (one.at or ctx.as_of, holder.paid[one.achievement_id] + one.xp_moves) for one in plan.redated if one.achievement_id in holder.paid
    ]
    return Before(
        held=held, xp=plan.total_xp - since - sum(holder.paid.get(trophy_id, 0) for trophy_id in standing_ones), gains=gains,
        asks=lambda owned: required_of(holder.user_id, ctx.ranked, ctx.lacking, frozenset(owned)),
        left_out=sum(row.xp for row in plan.watch.deleted if row.reference.partition(":")[0] in ctx.left_out) if plan.watch else 0,
    )


def _series_to_find(player: Player) -> frozenset[str]:
    """Those no library holds and nobody knows the number of: they may count once they are found."""
    held = {clue for title in player.inventory.titles for clue in (title.series_key, title.series_id) if clue}
    return frozenset(
        name for play in player.finished
        if play.item_type == EPISODE and (name := plain_name(play.series_name)) and player.series_number(play) is None
        and held.isdisjoint((name, play.series_id))
    )


def fingerprint(ctx: Context, players: Collection[PlayerPlan]) -> str:
    """What applying refuses to go beyond. A date that moves alone changes nothing of it, nor does what is
    watched after ``as_of``, nor a check that gives meanwhile what the plan was to give: dated anew, it comes to the same."""
    digest = hashlib.sha256(",".join(str(user_id) for user_id in sorted(ctx.watched_by.scope)).encode())
    for plan in sorted(players, key=lambda plan: plan.user_id):
        for sign, some in (("+", (*plan.given, *plan.redated)), ("-", plan.taken)):
            digest.update(f"|{plan.user_id}{sign}{','.join(sorted(one.achievement_id for one in some))}".encode())
    digest.update(watch_xp_recalc.fingerprint(ctx.watched_by, ctx.watch_xp).encode())
    return digest.hexdigest()[:16]
