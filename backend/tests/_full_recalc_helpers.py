"""A past to recalculate, and what an application would write of a plan (fictitious data)."""
import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, insert, select, update

from constants.full_recalc import RECALC_AWAITED_KEY, XP_HISTORY_START_KEY
from models.portal.achievement import Achievement, UserAchievement
from models.portal.profile import UserProfile
from models.portal.xp_ledger import XpLedger
from models.user import User
from services.portal.achievements import seed_achievements
from services.portal.full_recalc import Plan, PlayerPlan, plan_all
from services.portal.gdpr import GDPR_ENABLED_KEY, purge_pending_deletions
from services.portal.xp import (
    ACHIEVEMENT_XP_ACTION,
    achievement_xp_reference,
    level_from_xp,
)
from services.settings import set_setting
from tests._portal_profile_helpers import make_portal_user

DAY, HOUR, MINUTE = timedelta(days=1), timedelta(hours=1), timedelta(minutes=1)
# When the installations of these tests were updated: their past was won by the former rules.
UPDATED = datetime(2026, 6, 1, 12, tzinfo=UTC)
LONG_BEFORE = UPDATED - 400 * DAY
# When their trophies were won, and when they are recalculated.
WON, NOW = UPDATED - 30 * DAY, datetime(2026, 6, 15, 12, tzinfo=UTC)


async def updated(db, at: datetime = UPDATED, history: datetime = LONG_BEFORE) -> None:
    """The marks migration 107 leaves."""
    await set_setting(db, RECALC_AWAITED_KEY, at.isoformat())
    await set_setting(db, XP_HISTORY_START_KEY, history.isoformat())


async def two_players(db) -> dict[str, int]:
    """Alice and Bob, on an installation whose past waits to be recalculated."""
    await seed_achievements(db)
    ids = {name: (await make_portal_user(db, username=name))[0].id for name in ("alice", "bob")}
    await updated(db)
    await there_since(db)
    return ids


async def there_since(db, at: datetime = LONG_BEFORE) -> None:
    """Every account so far was there by then: a plan leaves out whoever came after the moment it is about."""
    await db.execute(update(User).values(created_at=at))
    await db.commit()


async def user_of(db, name: str) -> User:
    return await db.scalar(select(User).where(User.username == name))


async def erase_account(db, user_id: int) -> None:
    """As the daily job does for a member who asked for it."""
    await set_setting(db, GDPR_ENABLED_KEY, "true")
    await db.execute(update(User).where(User.id == user_id).values(pending_deletion_at=UPDATED))
    await db.commit()
    assert await purge_pending_deletions(db) == 1
    db.expire_all()


async def plan_of(db, user_id: int, as_of: datetime = NOW, **options) -> PlayerPlan:
    plan = await plan_all(db, as_of, **options)
    assert plan.failed == ()
    return next(one for one in plan.players if one.user_id == user_id)


def said_of(plan: PlayerPlan, trophy_id: str):
    """What the plan says of one trophy."""
    return next((one for one in (*plan.given, *plan.redated, *plan.taken, *plan.kept) if one.achievement_id == trophy_id), None)


async def hold(
    db, user_id: int, trophy_id: str, won_at: datetime | None = WON, *, xp: int | None = None, paid: bool = True,
) -> None:
    """A trophy won, with what it brought: the XP of the catalogue, unless told otherwise."""
    trophy = await db.get(Achievement, trophy_id)
    db.add(UserAchievement(
        user_id=user_id, achievement_id=trophy_id, progress=trophy.threshold, unlocked=True, unlocked_at=won_at, notified=True,
    ))
    if paid:
        await earn(db, user_id, ACHIEVEMENT_XP_ACTION, achievement_xp_reference(trophy_id), trophy.xp_reward if xp is None else xp, won_at or UPDATED)
    await db.commit()


async def earn(db, user_id: int, action: str, reference: str, xp: int, at: datetime) -> None:
    db.add(XpLedger(user_id=user_id, action=action, reference=reference, xp=xp, created_at=at))
    profile = await db.scalar(select(UserProfile).where(UserProfile.user_id == user_id))
    profile.xp = (profile.xp or 0) + xp
    profile.level = level_from_xp(profile.xp)
    await db.flush()


async def drawn_trophies(db, rng: random.Random, user_ids: list[int]) -> None:
    """Trophies won long ago, some since the update, some without a date or without XP."""
    trophies = (await db.scalars(select(Achievement).order_by(Achievement.id))).all()
    for user_id in user_ids:
        for trophy in rng.sample(trophies, 45):
            won_at = rng.choice((UPDATED - rng.randrange(1, 700) * DAY,) * 5 + (UPDATED + rng.randrange(1, 100) * DAY, None))
            await hold(db, user_id, trophy.id, won_at, xp=trophy.xp_reward * rng.choice((1, 1, 1, 2)), paid=rng.random() < 0.9)


async def write(db, plan: Plan) -> None:
    """The writing, without its lock, its backup and its journal, that are for another day."""
    for player in plan.players:
        await _write(db, player, plan.as_of)
    await db.commit()


async def _write(db, plan: PlayerPlan, as_of: datetime) -> None:
    theirs = UserAchievement.user_id == plan.user_id
    references = [achievement_xp_reference(one.achievement_id) for one in (*plan.taken, *plan.redated)]
    paid = dict((await db.execute(select(XpLedger.reference, XpLedger.xp).where(
        XpLedger.user_id == plan.user_id, XpLedger.action == ACHIEVEMENT_XP_ACTION, XpLedger.reference.in_(references),
    ))).all())
    gone = [row.id for row in plan.watch.deleted] if plan.watch else []
    await db.execute(delete(XpLedger).where(XpLedger.id.in_(gone)))
    await db.execute(delete(XpLedger).where(XpLedger.user_id == plan.user_id, XpLedger.reference.in_(references)))
    for one in plan.taken:
        await db.execute(update(UserAchievement).where(theirs, UserAchievement.achievement_id == one.achievement_id).values(
            unlocked=False, unlocked_at=None, notified=False, window_due=False, progress=one.progress,
        ))
    rows = [{"action": row.action, "reference": row.reference, "xp": row.xp, "created_at": row.at} for row in (plan.watch.inserted if plan.watch else ())]
    for one in plan.redated:
        await db.execute(update(UserAchievement).where(theirs, UserAchievement.achievement_id == one.achievement_id).values(unlocked_at=one.at))
        if (reference := achievement_xp_reference(one.achievement_id)) in paid:
            rows.append({"action": ACHIEVEMENT_XP_ACTION, "reference": reference, "xp": paid[reference] + one.xp_moves, "created_at": one.at or as_of})
    for one in plan.given:
        await db.execute(delete(UserAchievement).where(theirs, UserAchievement.achievement_id == one.achievement_id))
        db.add(UserAchievement(
            user_id=plan.user_id, achievement_id=one.achievement_id, progress=1, unlocked=True, unlocked_at=one.at, notified=True,
        ))
        if one.xp:
            rows.append({"action": ACHIEVEMENT_XP_ACTION, "reference": achievement_xp_reference(one.achievement_id), "xp": one.xp, "created_at": one.at or as_of})
    if rows:
        await db.execute(insert(XpLedger), [{"user_id": plan.user_id, **row} for row in rows])
    await db.execute(update(UserProfile).where(UserProfile.user_id == plan.user_id).values(
        xp=plan.xp_after, level=plan.level_after, **plan.decorations,
    ))
