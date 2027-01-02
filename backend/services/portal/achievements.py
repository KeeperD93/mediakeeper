"""
Achievement system facade — public API + the check that follows whatever a player does.

What each trophy asks is in ``trophy_rules``, as calculations that write nothing. Here, and
nowhere else, a trophy is unlocked, paid and announced.

  - trophy_rules/                — the rule of every trophy, and what it reads of a player
  - achievements_utils/          — shared helpers (update_progress, user filter, watch time)
  - achievements_seed.py         — seed definitions into DB on startup
  - achievements_profile.py      — build profile trophy payload
  - achievements_seasonal.py     — compute unlock years for seasonal secrets
  - achievements_required.py     — what the Masters, the last one and the percentage ask for
  - achievements_badges.py       — pin/unpin + leaderboard

Consumers import from this file, not the split files, to keep the public API stable.
"""
import logging
import time
from collections.abc import Collection, Mapping
from dataclasses import replace
from datetime import datetime
from math import inf

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.datetimes import to_utc
from models.portal.achievement import Achievement, UserAchievement
from models.portal.profile import UserProfile
from services.portal.achievement_defs_constants import PLACEHOLDER_IDS
from services.portal.achievements_badges import get_leaderboard, pin_badge, unpin_badge
from services.portal.achievements_profile import (
    get_achievements_for_profile,
    get_achievements_of_another,
)
from services.portal.achievements_required import (
    load_required_trophies,
    master_thresholds,
    threshold_of,
)
from services.portal.achievements_seed import seed_achievements
from services.portal.achievements_utils import (
    MAX_PINNED_BADGES,
    _load_user_achievement_map,
    update_progress,
)
from services.portal.finished_series import keep_finished
from services.portal.maintenance import is_maintenance_enabled
from services.portal.progress_notifications import notify_unlocks
from services.portal.recalc_awaited import is_recalculation_awaited
from services.portal.recalc_lock import outside_recalculation
from services.portal.trophy_rules import (
    BESIDE_WATCHING,
    RULES,
    Need,
    Player,
    Progress,
    load_player,
    rule_key,
)
from services.portal.xp import account_earns

logger = logging.getLogger("mediakeeper.portal.achievements")

__all__ = [
    "BESIDE_WATCHING",
    "MAX_PINNED_BADGES",
    "check_all_achievements",
    "get_achievements_for_profile",
    "get_achievements_of_another",
    "get_leaderboard",
    "pin_badge",
    "safe_check_all_achievements",
    "safe_check_all_achievements_in_new_session",
    "seed_achievements",
    "unpin_badge",
    "update_progress",
]


def _held(ua_map: Mapping[str, UserAchievement]) -> dict[str, datetime | None]:
    """The trophies unlocked so far, with the date of each."""
    return {trophy_id: to_utc(ua.unlocked_at) for trophy_id, ua in ua_map.items() if ua.unlocked}


def _still_to_earn(
    trophies: Collection[Achievement], held: Collection[str], only: Collection[str] | None,
) -> dict[str, list[Achievement]]:
    """The trophies a rule can still give, or ``only`` these ones, by rule, in the order the rules are asked in.

    Placeholders are skipped: they stay in the database so older rows survive and the
    catalogue stays stable, but nothing is read for them.
    """
    by_rule: dict[str, list[Achievement]] = {}
    for trophy in trophies:
        key = rule_key(trophy.id, trophy.condition_type)
        if key and trophy.id not in held and trophy.id not in PLACEHOLDER_IDS:
            by_rule.setdefault(key, []).append(trophy)
    return {key: by_rule[key] for key in RULES if key in by_rule and (only is None or key in only)}


def _answer(key: str, player: Player) -> Progress | None:
    """What a rule answers, ``None`` when it breaks: the others are still asked."""
    try:
        return RULES[key].read(player)
    except Exception:
        logger.exception("achievements rule failed", extra={"rule": key})
        return None


async def _at_its_turn(
    db: AsyncSession, user_id: int, key: str, player: Player, ua_map: Mapping[str, UserAchievement],
) -> Player:
    """The player as the rule reads them: with what this check has just given, when it asks for it."""
    if not RULES[key].at_its_turn:
        return player
    player = replace(player, held=_held(ua_map))
    if Need.PROFILE not in RULES[key].needs:
        return player
    return replace(player, level=await db.scalar(select(UserProfile.level).where(UserProfile.user_id == user_id)))


async def _write_progress(
    db: AsyncSession, user_id: int, on_the_way: list[tuple[str, int, int]], ua_map: dict[str, UserAchievement],
) -> None:
    """How far each trophy still to earn is: its id, its progress and its threshold.

    An unlock commits at once. These are written together, so in the order everybody takes these rows
    (``notify_unlocks``), the new ones last as they hold the account; and committed, for the bell to
    take its own in that order holding none.
    """
    on_the_way.sort(key=lambda moved: ua_map[moved[0]].id if moved[0] in ua_map else inf)
    for trophy_id, value, threshold in on_the_way:
        await update_progress(db, user_id, trophy_id, new_value=value, threshold=threshold, ua_map=ua_map)
    await db.commit()


async def check_all_achievements(
    db: AsyncSession,
    user_id: int,
    *,
    only: Collection[str] | None = None,
    unlocks: list[dict] | None = None,
) -> list[dict]:
    """
    Ask every rule a trophy still depends on, or ``only`` these ones, and store what it answers.
    Returns list of newly unlocked achievements (for notification).
    Called whole after a watch session closes or an import; with ``BESIDE_WATCHING`` for what a member does
    beside watching (a message, a request, a list); never on a visit, but for ``only``.

    When ``unlocks`` is given, each unlock lands in it as soon as it is granted,
    so the caller keeps them even if the check raises afterwards.

    Skipped while everything is recalculated, or about to be: the next check reads it all again.
    """
    if unlocks is None:
        unlocks = []
    async with outside_recalculation(db) as is_free:
        if is_free and not await _is_about_to_be_recalculated(db):
            await _check(db, user_id, only, unlocks)
        else:
            logger.info("achievements check skipped: everything is recalculated, or about to be", extra={"user_id": user_id})
    return unlocks


async def _is_about_to_be_recalculated(db: AsyncSession) -> bool:
    """The portal is closed and its past waits: a check would give all of it at once, on the day of today, and say so."""
    return await is_recalculation_awaited(db) and await is_maintenance_enabled(db)


async def _check(
    db: AsyncSession, user_id: int, only: Collection[str] | None, unlocks: list[dict],
) -> None:
    # Whoever or whatever triggers the check, an account that may not earn gets nothing.
    if not await account_earns(db, user_id):
        return

    trophies = (await db.execute(select(Achievement))).scalars().all()
    ua_map = await _load_user_achievement_map(db, user_id)
    held = _held(ua_map)
    to_earn = _still_to_earn(trophies, held, only)
    player = await load_player(db, user_id, to_earn)
    if player is None:
        return
    required = await load_required_trophies(db, user_id)
    thresholds = master_thresholds(required)
    player = replace(player, held=held, required=required)

    answered = []
    on_the_way: list[tuple[str, int, int]] = []
    for key, tiers in to_earn.items():
        progress = _answer(key, await _at_its_turn(db, user_id, key, player, ua_map))
        if progress is None:
            continue
        answered.append(key)
        for trophy in tiers:
            threshold = threshold_of(trophy, thresholds)
            if not progress.met(threshold):
                on_the_way.append((trophy.id, progress.toward(threshold), threshold))
            elif unlock := await update_progress(
                db, user_id, trophy.id, new_value=progress.toward(threshold), threshold=threshold, ua_map=ua_map,
            ):
                unlocks.append(unlock)

    await _write_progress(db, user_id, on_the_way, ua_map)

    # Told about once every rule has answered: a trophy given by one can be the threshold
    # of a trophy of the next, and both belong on the bell. Read from the rows, so a run
    # that broke earlier catches up here.
    await notify_unlocks(db, user_id, ua_map, {trophy.id: trophy.name_key for trophy in trophies})

    await db.commit()
    await keep_finished(db, user_id, player, answered)
    await db.commit()


async def safe_check_all_achievements(
    db: AsyncSession,
    user_id: int,
    source: str,
    *,
    only: Collection[str] | None = None,
    silent: bool = True,
) -> list[dict]:
    """Best-effort wrapper around ``check_all_achievements``.

    Logs a structured ``achievements run`` event with the call ``source``
    and the duration in milliseconds, regardless of outcome. Failures are
    swallowed when ``silent=True`` (the default for background triggers
    fired from request handlers) so a regression in the check cannot
    break the originating endpoint.

    A failure rolls the session back so the caller can go on with it: nothing
    the session had not committed survives, and every instance it holds is
    expired. Callers commit their own work first and touch no ORM object
    loaded before the call. A silent failure still returns the unlocks
    granted before it: ``update_progress`` commits each one as it grants it.

    ``source`` is a free-form label; conventional values include
    ``"playback_close"``, ``"chat_message"``,
    ``"request_created"``, ``"request_status_change"``, ``"ticket_created"``,
    ``"avatar_changed"``, ``"event_created"``, ``"list_created"``,
    ``"list_privacy_changed"``, ``"list_items_added"``, ``"poll_answered"``,
    ``"first_visit"``, ``"manual_check"``, ``"admin_recheck"``.
    """
    started = time.perf_counter()
    unlocks: list[dict] = []
    try:
        await check_all_achievements(db, user_id=user_id, only=only, unlocks=unlocks)
    except Exception:
        logger.exception(
            "achievements run failed",
            extra={"user_id": user_id, "source": source},
        )
        try:
            await db.rollback()
        except Exception:
            logger.exception(
                "achievements run rollback failed",
                extra={"user_id": user_id, "source": source},
            )
        if not silent:
            raise
    finally:
        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        logger.info(
            "achievements run",
            extra={
                "user_id": user_id,
                "source": source,
                "duration_ms": duration_ms,
                "unlocks": len(unlocks),
            },
        )
    return unlocks


async def safe_check_all_achievements_in_new_session(
    user_id: int,
    source: str,
    *,
    only: Collection[str] | None = None,
) -> list[dict]:
    """Convenience wrapper for FastAPI ``BackgroundTasks``: opens a fresh
    DB session so the background work does not depend on the request-scoped
    session, which may already be closed by the time the task runs.
    Always silent (failures are logged, never raised)."""
    from core.database import AsyncSessionLocal
    async with AsyncSessionLocal() as db:
        return await safe_check_all_achievements(
            db, user_id=user_id, source=source, only=only, silent=True,
        )
