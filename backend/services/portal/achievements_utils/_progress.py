"""Progression/unlock + hygiene of user_achievements rows."""
import logging
from datetime import datetime, timezone

from sqlalchemy import desc, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from models.portal.achievement import Achievement, UserAchievement
from services.portal.xp import (
    ACHIEVEMENT_XP_ACTION,
    achievement_xp_reference,
    grant_xp,
    locked_profile,
)

logger = logging.getLogger("mediakeeper.portal.achievements")

MAX_PINNED_BADGES = 5


async def update_progress(
    db: AsyncSession,
    user_id: int,
    achievement_id: str,
    new_value: int | None = None,
    increment: int = 1,
    threshold: int | None = None,
    ua_map: dict[str, UserAchievement] | None = None,
) -> dict | None:
    """
    Set or increment progress on an achievement.
    If new_value is given, sets progress to that value (for absolute counters).
    Otherwise increments by `increment`.
    `threshold` is what it asks of this player, when that is not the same for everybody.
    Returns unlock info if newly unlocked.
    """
    achievement = await db.get(Achievement, achievement_id)
    if not achievement:
        return None

    ua = ua_map.get(achievement_id) if ua_map is not None else await _get_user_achievement_row(db, user_id, achievement_id)
    goal = achievement.threshold if threshold is None else threshold
    if ua is None:
        wins = (increment if new_value is None else new_value) >= goal
        ua = await _insert_user_achievement(db, user_id, achievement_id, wins=wins)
        if ua_map is not None:
            ua_map[achievement_id] = ua

    if ua.unlocked:
        return None

    progress = new_value if new_value is not None else ua.progress + increment
    values: dict = {}
    if progress != ua.progress:
        values["progress"] = progress
    if progress >= goal:
        values |= {"unlocked": True, "unlocked_at": datetime.now(timezone.utc)}

    if values and await _write_if_still_locked(db, ua, values) and ua.unlocked:
        logger.info("[ACHIEVEMENT] user_id=%s unlocked '%s'", user_id, achievement_id)
        # The XP grant commits the unlock with it, refusals included; when it returns
        # before (no reward, an account that no longer earns), commit here.
        if await _grant_xp(db, user_id, achievement.id, achievement.xp_reward) is None:
            await db.commit()
        return {
            "achievement_id": achievement_id,
            "name_key": achievement.name_key,
            "icon": achievement.icon,
            "tier": achievement.tier,
            "xp_reward": achievement.xp_reward,
        }
    return None


async def _write_if_still_locked(db: AsyncSession, ua: UserAchievement, values: dict) -> bool:
    """``False`` when the row was unlocked since the caller read it, by another check or by an
    admin: it keeps the date and the count it was given with."""
    written = await db.execute(
        update(UserAchievement)
        .where(UserAchievement.id == ua.id, UserAchievement.unlocked.is_not(True))
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    if not written.rowcount:
        return False
    for name, value in values.items():
        set_committed_value(ua, name, value)
    return True


async def _insert_user_achievement(
    db: AsyncSession, user_id: int, achievement_id: str, *, wins: bool
) -> UserAchievement:
    """Insert the user's row for this trophy, or hand back the one a concurrent
    check committed after the caller read its map. ``wins``: its XP comes next."""
    # Explicit ``unlocked=False`` here, even though the column has a
    # ``server_default="false"``: under SQLite the default is stored
    # as the TEXT 'false' which SQLAlchemy's Boolean type can read
    # back as Python truthy on subsequent loads. Setting the Python
    # attribute up front pins the value and avoids that drift.
    ua = UserAchievement(
        user_id=user_id,
        achievement_id=achievement_id,
        progress=0,
        unlocked=False,
        notified=False,
    )
    try:
        # ``begin_nested`` flushes pending changes first: only this insert can roll back.
        async with db.begin_nested():
            if wins:
                # A deletion takes the trophies there are, then the profile, then the account. A new row holds
                # the account: the profile comes before it. A row already there comes before the profile, that
                # the failed insert lets go of.
                await locked_profile(db, user_id)
            db.add(ua)
            await db.flush()
    except IntegrityError:
        existing = (await db.execute(
            select(UserAchievement).where(
                UserAchievement.user_id == user_id,
                UserAchievement.achievement_id == achievement_id,
            )
        )).scalar_one_or_none()
        if existing is None:
            raise  # not a duplicate: the account or the trophy is gone
        logger.debug(
            "[ACHIEVEMENT] concurrent insert recovered: user_id=%s achievement=%s",
            user_id, achievement_id,
        )
        return existing
    return ua


async def _grant_xp(
    db: AsyncSession, user_id: int, achievement_id: str, amount: int
) -> dict | None:
    return await grant_xp(
        db,
        user_id,
        ACHIEVEMENT_XP_ACTION,
        achievement_xp_reference(achievement_id),
        xp_override=amount,
    )


async def _load_user_achievement_map(
    db: AsyncSession, user_id: int
) -> dict[str, UserAchievement]:
    rows = (await db.execute(
        select(UserAchievement)
        .where(UserAchievement.user_id == user_id)
        .order_by(
            UserAchievement.achievement_id,
            desc(UserAchievement.unlocked),
            desc(UserAchievement.progress),
            desc(UserAchievement.id),
        )
    )).scalars().all()

    ua_map: dict[str, UserAchievement] = {}
    duplicates = []
    for row in rows:
        if row.achievement_id in ua_map:
            duplicates.append(row)
            continue
        ua_map[row.achievement_id] = row

    if duplicates:
        for row in duplicates:
            await db.delete(row)
        await db.flush()
        logger.warning(
            "[ACHIEVEMENTS] Removed %s duplicate user_achievements rows for user_id=%s",
            len(duplicates),
            user_id,
        )

    return ua_map


async def _get_user_achievement_row(
    db: AsyncSession, user_id: int, achievement_id: str
) -> UserAchievement | None:
    return (await _load_user_achievement_map(db, user_id)).get(achievement_id)


async def _enforce_user_achievement_uniqueness(db: AsyncSession) -> None:
    try:
        rows = (await db.execute(
            select(UserAchievement)
            .order_by(
                UserAchievement.user_id,
                UserAchievement.achievement_id,
                desc(UserAchievement.unlocked),
                desc(UserAchievement.progress),
                desc(UserAchievement.id),
            )
        )).scalars().all()

        seen = set()
        removed = 0
        for row in rows:
            key = (row.user_id, row.achievement_id)
            if key in seen:
                await db.delete(row)
                removed += 1
                continue
            seen.add(key)

        if removed:
            await db.flush()
            logger.warning(
                "[ACHIEVEMENTS] Removed %s duplicate user_achievements rows before indexing",
                removed,
            )

        await db.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_achievements_user_achievement "
            "ON user_achievements (user_id, achievement_id)"
        ))
        await db.commit()
    except Exception as e:
        logger.debug("[ACHIEVEMENTS] uniqueness enforcement skipped: %s", e)
