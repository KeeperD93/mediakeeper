"""Who a notification may reach — the one gate between a producer and the bell.

A member's choices are kept as deviations from the catalogue's defaults
(:mod:`constants.notifications`), so this module answers a single question: of
these readers, which ones asked to be told about this situation?

A situation turned off writes no bell row and sends nothing to the devices
(decision of 2026-12-21): each of them stays readable on its own page, so
nothing is lost by going quiet.
"""
import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import FAMILY_ORDER, SITUATIONS, Situation
from models.portal.notification_settings import UserNotificationSettings
from services.portal.admin_users_constants import ROLE_ADMIN, ROLE_MODERATOR

logger = logging.getLogger("mediakeeper.portal.notification_prefs")


def allows(kind: str, choices: dict | None) -> bool:
    """Whether a reader holding ``choices`` asked to be told about ``kind``.

    Reads the choice against the catalogue's default, and nothing else.
    Whether a situation can be turned off at all is the catalogue's
    ``mandatory`` flag, which the callers read for themselves.
    """
    situation = SITUATIONS.get(kind)
    # A type the catalogue does not list yet goes through: a situation wired
    # before its line exists must reach the bell, not vanish on the way.
    if situation is None:
        return True
    chosen = (choices or {}).get(kind)
    # Anything but a boolean is not a choice the settings screen can write.
    return chosen if isinstance(chosen, bool) else situation.default_on


async def _choices_of(db: AsyncSession, user_ids: list[int]) -> dict[int, dict]:
    """The stored deviations of these accounts, keyed by account.

    An account that never moved a box has no row at all, hence no key here.
    """
    rows = await db.execute(
        select(
            UserNotificationSettings.user_id,
            UserNotificationSettings.situations,
        ).where(UserNotificationSettings.user_id.in_(user_ids))
    )
    return {user_id: (situations or {}) for user_id, situations in rows.all()}


async def readers_of(db: AsyncSession, user_ids: list[int], kind: str) -> list[int]:
    """Of ``user_ids``, those who asked to be told about ``kind``, in order.

    A mandatory situation, and one the catalogue does not know, reach everyone
    without a query: nobody can have turned them off.
    """
    situation = SITUATIONS.get(kind)
    if situation is None or situation.mandatory:
        return list(user_ids)
    stored = await _choices_of(db, user_ids)
    return [user_id for user_id in user_ids if allows(kind, stored.get(user_id))]


def _reaches(situation: Situation, role: str | None, backoffice: bool) -> bool:
    if situation.backoffice_only:
        return role == ROLE_ADMIN and backoffice
    if situation.admin_only:
        return role == ROLE_ADMIN
    return role in (ROLE_ADMIN, ROLE_MODERATOR) or not situation.staff_only


def visible_situations(role: str | None, *, backoffice: bool) -> list[tuple[str, Situation]]:
    """The lines a reader of this role is shown, in the catalogue's order.

    The team's lines are the notifications only an administrator, only one let
    into the ``backoffice``, or only the two staff roles ever receive: nobody else
    is offered a choice about them.
    """
    return [
        (kind, situation) for kind, situation in SITUATIONS.items()
        if _reaches(situation, role, backoffice)
    ]


def unsettable(wanted: dict[str, bool], role: str | None, *, backoffice: bool) -> set[str]:
    """Of the lines named, those this reader may not set at all: unknown to the
    catalogue, hidden from their role, or locked on for everyone."""
    settable = {
        kind
        for kind, situation in visible_situations(role, backoffice=backoffice)
        if not situation.mandatory
    }
    return set(wanted) - settable


async def state_of(
    db: AsyncSession, user_id: int, role: str | None, *, backoffice: bool,
) -> list[dict]:
    """Every line this reader is shown, by family, with the state it reads in."""
    stored = (await _choices_of(db, [user_id])).get(user_id)
    grouped: dict[str, list[dict]] = {}
    for kind, situation in visible_situations(role, backoffice=backoffice):
        grouped.setdefault(situation.family, []).append(
            {
                "kind": kind,
                # ``allows`` answers on the choice alone; a locked line is on
                # whatever the account happens to hold for it.
                "enabled": situation.mandatory or allows(kind, stored),
                "mandatory": situation.mandatory,
            }
        )
    return [
        {"key": family, "situations": grouped[family]}
        for family in FAMILY_ORDER
        if family in grouped
    ]


async def _ensure_row(db: AsyncSession, user_id: int) -> None:
    """Give this account its row, if it does not hold one yet."""
    try:
        async with db.begin_nested():
            db.add(UserNotificationSettings(user_id=user_id, situations={}))
            await db.flush()
    except IntegrityError:
        # Two tabs of the same account saved at once: the other one got there
        # first, and its row is the one both of them go on to write.
        logger.debug("[NOTIF_PREFS] account %s already holds its row", user_id)


async def hold_row(db: AsyncSession, user_id: int) -> UserNotificationSettings:
    """This account's row, given to it if need be and held for the length of the
    transaction.

    populate_existing: the row may already be loaded in this session, and the
    lock alone would leave its older choices in place to be written back over
    whatever the other tab just saved.
    """
    await _ensure_row(db, user_id)
    return (
        await db.execute(
            select(UserNotificationSettings)
            .where(UserNotificationSettings.user_id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def save_choices(db: AsyncSession, user_id: int, wanted: dict[str, bool]) -> None:
    """Write what this reader moved away from the defaults, and only that.

    A line put back on its default leaves the row rather than being stored as
    agreement, so a default changed later still follows for them. Lines the
    body does not name keep the state they had. The caller is the one that
    refuses a line this reader may not set (``unsettable``).
    """
    row = await hold_row(db, user_id)
    merged = dict(row.situations or {})
    for kind, situation in SITUATIONS.items():
        if kind not in wanted:
            continue
        if wanted[kind] == situation.default_on:
            merged.pop(kind, None)
        else:
            merged[kind] = wanted[kind]
    row.situations = merged
    db.add(row)
    await db.commit()
