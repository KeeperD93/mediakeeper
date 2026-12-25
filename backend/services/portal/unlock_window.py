"""The "Trophy unlocked!" window of the portal: the trophies it still owes a member.

``window_due`` is its mark, apart from the bell's ``notified``: the bell speaks as a trophy is
won, the window waits for its winner to look at the portal. The bell sets it as it speaks
(:mod:`services.portal.progress_notifications`); the page that shows the trophy takes it off.

One choice of the member rules both: turned off, nothing shows, not even what waited, and
turned back on, it brings nothing back.
"""
from datetime import timedelta

from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import NOTIF_ACHIEVEMENT_UNLOCKED
from core.datetimes import to_utc
from models.portal.achievement import Achievement, UserAchievement
from models.portal.xp_ledger import XpLedger
from services.portal.notification_prefs import readers_of
from services.portal.xp import ACHIEVEMENT_XP_ACTION, achievement_xp_reference

# A win and its XP are written together, the XP dated from the start of the check.
_SAME_WIN = timedelta(hours=1)


def _due(user_id: int) -> tuple:
    # Unlocked still: a trophy taken back meanwhile is no longer news.
    return (
        UserAchievement.user_id == user_id,
        UserAchievement.unlocked.is_(True),
        UserAchievement.window_due.is_(True),
    )


def _in_order(*conditions) -> ColumnElement[bool]:
    """These rows, locked in the order the check takes its marks one by one (``notify_unlocks``):
    whoever wants the same ones waits, instead of deadlocking."""
    rows = select(UserAchievement.id).where(*conditions).order_by(UserAchievement.id)
    return UserAchievement.id.in_(rows.with_for_update())


async def _is_on(db: AsyncSession, user_id: int) -> bool:
    return bool(await readers_of(db, [user_id], NOTIF_ACHIEVEMENT_UNLOCKED))


async def count_due(db: AsyncSession, user_id: int) -> int:
    due = await db.scalar(select(func.count(UserAchievement.id)).where(*_due(user_id)))
    # Asked every 30 seconds by every open page, and nearly always 0: the choice is read past it.
    return due if due and await _is_on(db, user_id) else 0


async def list_due(db: AsyncSession, user_id: int) -> list[dict]:
    """What the window has to show, the rarest first: past a few, it only counts the rest.

    ``xp`` is what each trophy just paid, not what the catalogue says: more during a bonus,
    nothing for one an administrator gave, nor for one taken back then won again."""
    if not await _is_on(db, user_id):
        return []
    won = (await db.execute(
        select(Achievement, UserAchievement.unlocked_at)
        .join(UserAchievement, UserAchievement.achievement_id == Achievement.id)
        .where(*_due(user_id))
        .order_by(Achievement.tier.desc(), UserAchievement.unlocked_at, Achievement.id)
    )).all()
    since = {achievement_xp_reference(trophy.id): moment - _SAME_WIN for trophy, at in won if (moment := to_utc(at))}
    paid = await db.execute(select(XpLedger.reference, XpLedger.xp, XpLedger.created_at).where(
        XpLedger.user_id == user_id,
        XpLedger.action == ACHIEVEMENT_XP_ACTION,
        XpLedger.reference.in_(list(since)),
    ))
    xp_of = {reference: xp for reference, xp, at in paid if (moment := to_utc(at)) and moment >= since[reference]}
    return [
        {
            "id": trophy.id,
            "name_key": trophy.name_key,
            "icon": trophy.icon,
            "xp": xp_of.get(achievement_xp_reference(trophy.id), 0),
        }
        for trophy, _ in won
    ]


async def mark_shown(db: AsyncSession, user_id: int, trophies: list[str]) -> list[str]:
    """Take these off what is due, and say which were: of two pages, one alone gets each."""
    if not await _is_on(db, user_id):
        return []
    shown = await db.scalars(
        update(UserAchievement)
        .where(_in_order(*_due(user_id), UserAchievement.achievement_id.in_(trophies)))
        .values(window_due=False)
        .returning(UserAchievement.achievement_id)
        .execution_options(synchronize_session=False)
    )
    taken = list(shown)
    await db.commit()
    return taken


async def forget_if_turned_on(db: AsyncSession, user_id: int, choices: dict[str, bool]) -> None:
    """The member is saving these ``choices``: news of trophies turned back on starts from
    there, for the bell too. The caller commits, with the choices."""
    if choices.get(NOTIF_ACHIEVEMENT_UNLOCKED) and not await _is_on(db, user_id):
        await db.execute(
            update(UserAchievement)
            .where(_in_order(
                UserAchievement.user_id == user_id,
                UserAchievement.unlocked.is_(True),
                or_(UserAchievement.window_due.is_(True), UserAchievement.notified.is_(False)),
            ))
            .values(notified=True, window_due=False)
            .execution_options(synchronize_session=False)
        )
