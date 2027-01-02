"""Whether the Duplicates page keeps what it removes, and for how long: the same for every administrator."""
from typing import NamedTuple

from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_DUPLICATE_TRASH
from constants.duplicate_trash import (
    TRASH_DAYS_DEFAULT,
    TRASH_DAYS_MAX,
    TRASH_DAYS_SETTING,
    TRASH_ON_SETTING,
)
from core.database import lock_until_commit
from services.settings import get_settings_map, set_settings_map

_OFF, _ON = "false", "true"


class TrashSettings(NamedTuple):
    on: bool
    days: int


async def get_trash_settings(db: AsyncSession) -> TrashSettings:
    """On, and thirty days, for whatever was never set or cannot be read."""
    told = await get_settings_map(db, [TRASH_ON_SETTING])
    return TrashSettings(told[TRASH_ON_SETTING] != _OFF, await chosen_days(db) or TRASH_DAYS_DEFAULT)


async def chosen_days(db: AsyncSession) -> int | None:
    """``None`` when nobody chose any here. MediaKeeper may have been installed again: each file then keeps the delay
    that held when its last day was counted."""
    return _as_days((await get_settings_map(db, [TRASH_DAYS_SETTING]))[TRASH_DAYS_SETTING])


def _as_days(told: str) -> int | None:
    return int(told) if told.isdecimal() and 1 <= int(told) <= TRASH_DAYS_MAX else None


async def would_keep_longer(db: AsyncSession, archived: object) -> bool:
    """Whether the days a backup holds are more than those that hold here. Anything but a text was written by hand,
    and PostgreSQL would refuse the whole backup for it."""
    days = _as_days(archived) if isinstance(archived, str) else None
    return days is not None and days > (await get_trash_settings(db)).days


async def save_trash_settings(db: AsyncSession, new: TrashSettings, replaces: TrashSettings) -> bool:
    """Save these in place of those the page showed, ``False`` when others were saved since."""
    # Of two administrators at the same instant, the second is told: no row to hold while nobody saved any.
    await lock_until_commit(db, LOCK_DUPLICATE_TRASH)
    if await get_trash_settings(db) != replaces:
        return False
    values = {TRASH_ON_SETTING: _ON if new.on else _OFF}
    if new.days != replaces.days:  # turned on or off alone, it takes from no file the delay it has
        values[TRASH_DAYS_SETTING] = str(new.days)
    await set_settings_map(db, values)
    return True
