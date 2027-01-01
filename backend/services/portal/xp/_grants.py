"""
Direct XP grants: who may earn, the ledger and the daily caps.

Direct grants:
  - daily_login:          10 XP  (first visit of a day)
  - request_created:       5 XP  (max 5/day)
  - poll_answered:       100 XP  (first answer to a poll that asks everyone; at its end when it hides the names)
  - achievement_unlocked: 20-100 (one-time per achievement, amount = ach.xp_reward)

Watch XP (``watch_movie``, ``watch_episode``) follows the title's runtime and
is paid when a title counts as watched (``_watch``), through the same ledger write.

Series completion, request approvals, day streaks and event participation
are rewarded through the achievement system (``completionist_*``,
``ambassador_*``, ``streak_days``, ``events_created``…) — they are NOT
granted by ``grant_xp`` directly.

Anti-abuse:
  - Unique constraint (user_id, action, reference) prevents double grants
  - Daily cap on request XP: 25 XP/day (5 requests)

A day is one of the instance, on its clock (``services.instance_time``).
"""
import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.leaderboard import LeaderboardPeriod
from constants.xp_actions import DAILY_VISIT_XP_ACTION, POLL_ANSWERED_XP_ACTION
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.instance_time import get_instance_zone
from services.portal._leaderboard_periods import period_bounds
from services.portal.account_state import ACTIVE_ACCOUNT
from services.portal.admin_users_constants import SOURCE_EMBY
from services.portal.xp_boost import boosted_xp, get_active_multiplier

from ._levels import MIN_LEVEL, level_from_xp

logger = logging.getLogger("mediakeeper.portal.xp")

DAILY_REQUEST_XP_CAP = 25

# XP amounts per action.
# `achievement_unlocked` is omitted on purpose — its amount is supplied by
# the caller via ``xp_override`` (each achievement carries its own reward).
XP_TABLE = {
    DAILY_VISIT_XP_ACTION: 10,
    "request_created": 5,
    POLL_ANSWERED_XP_ACTION: 100,
}

# What carries the XP a clamped removal could not take (``record_floor_adjustment``).
# Not earnable, so it is absent from XP_TABLE and from the boostable actions.
FLOOR_ADJUSTMENT_ACTION = "xp_floor_adjustment"


def achievement_xp_reference(achievement_id: str) -> str:
    return f"ach:{achievement_id}"


# An account linked to a media-server user: neither a local account nor a never-linked
# profile. Select User joined to UserProfile.
LINKED_ACCOUNT = and_(
    UserProfile.source == SOURCE_EMBY,
    UserProfile.emby_user_id.is_not(None),
    UserProfile.emby_user_id != "",
)
# Who earns XP and trophies, whatever triggers the grant: a linked account still live.
EARNING_ACCOUNT = and_(ACTIVE_ACCOUNT, LINKED_ACCOUNT)


async def account_earns(db: AsyncSession, user_id: int) -> bool:
    """Whether an account may earn XP and trophies (``EARNING_ACCOUNT``)."""
    stmt = select(User.id).join(UserProfile, UserProfile.user_id == User.id)
    return await db.scalar(stmt.where(User.id == user_id, EARNING_ACCOUNT)) is not None


async def locked_profile(db: AsyncSession, user_id: int) -> UserProfile | None:
    """The profile, row-locked until the caller's transaction ends.

    Every XP writer takes it before touching the ledger, so two writers queue
    on it instead of deadlocking. ``populate_existing``: the caller often holds
    this profile already, and the lock alone would leave its older XP to overwrite.
    """
    return (await db.execute(
        select(UserProfile)
        .where(UserProfile.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )).scalar_one_or_none()


def floor_adjustment(user_id: int, *, xp_before: int, xp_after: int, ledger_delta: int, origin: str) -> XpLedger | None:
    """The row that ``record_floor_adjustment`` writes, ``None`` when the floor stayed out of the way."""
    adjustment = (xp_after - xp_before) - ledger_delta
    if not adjustment:
        return None
    logger.info("[XP] floor adjustment of %s XP for user=%s, from %s", adjustment, user_id, origin)
    return XpLedger(
        user_id=user_id, action=FLOOR_ADJUSTMENT_ACTION, reference=f"{datetime.now(UTC).timestamp()}:{origin}", xp=adjustment,
    )


async def record_floor_adjustment(
    db: AsyncSession, user_id: int, *, xp_before: int, xp_after: int, ledger_delta: int,
    origin: str,
) -> int:
    """Keep the ledger sum equal to the profile's XP after a clamped write.

    ``ledger_delta`` is what the rows the caller wrote and deleted add up to. A
    profile cannot fall below 0, so a removal can take less from it than those
    rows say; the gap then needs a row of its own, or the ledger reads a total
    the player never had. Returns what it recorded, 0 when the floor stayed out
    of the way.

    The caller holds the profile, writes it first and commits: this only adds the
    row, in the profile-then-ledger order every XP writer follows.
    """
    row = floor_adjustment(user_id, xp_before=xp_before, xp_after=xp_after, ledger_delta=ledger_delta, origin=origin)
    if row is None:
        return 0
    db.add(row)
    return row.xp


async def _refused(db: AsyncSession) -> None:
    # Commit, not roll back: it releases the lock and keeps the caller's pending trophy unlock.
    await db.commit()


async def grant_xp(
    db: AsyncSession,
    user_id: int,
    action: str,
    reference: str,
    xp_override: int | None = None,
) -> dict | None:
    """
    Attempt to grant XP for an action. Returns the grant details if
    successful, or None if the account may not earn (``account_earns``) or
    the grant is blocked by anti-abuse rules.

    The unique constraint (user_id, action, reference) is the primary
    dedup mechanism — if the exact same grant was already recorded,
    the INSERT fails silently and we return None. Once the profile is
    locked, every path commits, refusals included.
    """
    base_xp = xp_override if xp_override is not None else XP_TABLE.get(action, 0)
    if base_xp <= 0:
        return None
    # Same rule as the trophy check, including for a request an admin files
    # on another account's behalf.
    if not await account_earns(db, user_id):
        return None

    # --- Apply active XP boost multipliers (Christmas, Halloween, etc.) ---
    xp_amount = boosted_xp(base_xp, await get_active_multiplier(db, action))

    # --- Profile first, then the ledger: the caps are read under the lock ---
    profile = await locked_profile(db, user_id)
    if profile is None:  # account deleted since ``account_earns``
        return await _refused(db)

    if action == "request_created":
        here = datetime.now(UTC).astimezone(await get_instance_zone(db))
        if await _daily_xp_sum(db, user_id, here, ("request_created",)) >= DAILY_REQUEST_XP_CAP:
            return await _refused(db)

    return await _credit_locked(db, profile, action, reference, xp_amount)


async def _credit_locked(
    db: AsyncSession, profile: UserProfile, action: str, reference: str, xp: int,
    *, at: datetime | None = None, logged: bool = True,
) -> dict | None:
    """Write one ledger row, dated ``at`` (now by default), add it to the locked
    ``profile`` and commit. ``None``, committed too, when the same grant exists."""
    user_id = profile.user_id
    entry = XpLedger(user_id=user_id, action=action, reference=reference, xp=xp)
    if at is not None:
        entry.created_at = at
    # The INSERT runs inside a SAVEPOINT so a duplicate (user_id, action,
    # reference) trips the unique constraint without invalidating the
    # outer transaction — callers keep the work they had pending in the
    # same session.
    try:
        async with db.begin_nested():
            db.add(entry)
            await db.flush()
    except IntegrityError:
        logger.debug("[XP] duplicate blocked: user=%s action=%s ref=%s", user_id, action, reference)
        return await _refused(db)

    total = (profile.xp or 0) + xp
    level = level_from_xp(total)
    leveled_up = level > (profile.level or MIN_LEVEL)
    profile.xp, profile.level = total, level
    if leveled_up:
        # Imported here: the bell reaches back into the profile and the push
        # chain, and this module is read by the ledger alone.
        from services.portal.progress_notifications import notify_level_up

        await notify_level_up(db, user_id, level)
    await db.commit()
    if logged:
        logger.info("[XP] granted %s XP to user=%s for %s ref=%s", xp, user_id, action, reference)
    return {"action": action, "xp": xp, "total_xp": total, "level": level, "leveled_up": leveled_up}


def _written_on_the_day_of(here: datetime) -> ColumnElement[bool]:
    """The ledger rows of the day of ``here``, a moment on the clock of the instance. The day ends
    too: a row dated later, by a server once set ahead, closes no day but its own."""
    today = period_bounds(LeaderboardPeriod.TODAY, here)
    tomorrow = period_bounds(LeaderboardPeriod.TODAY, here + timedelta(days=1))
    return and_(XpLedger.created_at >= today.start, XpLedger.created_at < tomorrow.start)


async def _visit_paid(db: AsyncSession, user_id: int, here: datetime) -> bool:
    """Whether the day of ``here`` already gave its XP, told by when the row was written: its
    reference names a day of the clock then in use, another zone or UTC before the days were local."""
    paid = select(XpLedger.id).where(
        XpLedger.user_id == user_id, XpLedger.action == DAILY_VISIT_XP_ACTION, _written_on_the_day_of(here),
    )
    return await db.scalar(paid.limit(1)) is not None


async def grant_daily_login_xp(
    db: AsyncSession, user_id: int
) -> dict | None:
    """The XP of the first visit of a day of the instance. Asked for at every one: the others
    only read. Of two first visits at once, the lock on the profile lets one through."""
    now = datetime.now(UTC)
    here = now.astimezone(await get_instance_zone(db))
    if await _visit_paid(db, user_id, here) or not await account_earns(db, user_id):
        return None
    multiplier = await get_active_multiplier(db, DAILY_VISIT_XP_ACTION, now)
    xp = boosted_xp(XP_TABLE[DAILY_VISIT_XP_ACTION], multiplier)

    profile = await locked_profile(db, user_id)
    if profile is None or await _visit_paid(db, user_id, here):
        return await _refused(db)
    reference = f"{here:%Y-%m-%d}@{here.tzinfo}"
    return await _credit_locked(db, profile, DAILY_VISIT_XP_ACTION, reference, xp, at=now)


async def grant_poll_xp(db: AsyncSession, profile: UserProfile, at: datetime) -> int:
    """The XP of an answer, for a ``profile`` the caller holds. Returns 0, without a commit, when the
    account may not earn. ``at``: when it is due, which the bonus and the day are those of, however
    late it is paid.

    The poll may be anonymous: nothing here says that they answered this one. The row keeps the day
    only, a reference that names no poll, and nothing is logged.
    """
    if not await account_earns(db, profile.user_id):
        return 0
    xp = boosted_xp(
        XP_TABLE[POLL_ANSWERED_XP_ACTION], await get_active_multiplier(db, POLL_ANSWERED_XP_ACTION, at),
    )
    day = period_bounds(LeaderboardPeriod.TODAY, at.astimezone(await get_instance_zone(db))).start
    await _credit_locked(db, profile, POLL_ANSWERED_XP_ACTION, uuid4().hex, xp, at=day, logged=False)
    return xp


async def _daily_xp_sum(
    db: AsyncSession,
    user_id: int,
    here: datetime,
    actions: tuple[str, ...],
) -> int:
    """Sum XP granted on the day of ``here`` for the given action types."""
    result = await db.execute(
        select(func.coalesce(func.sum(XpLedger.xp), 0)).where(
            XpLedger.user_id == user_id,
            XpLedger.action.in_(actions),
            _written_on_the_day_of(here),
        )
    )
    return result.scalar() or 0
