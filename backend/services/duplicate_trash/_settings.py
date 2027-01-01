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
    told = await get_settings_map(db, [TRASH_ON_SETTING, TRASH_DAYS_SETTING])
    days = told[TRASH_DAYS_SETTING]
    known = days.isdecimal() and 1 <= int(days) <= TRASH_DAYS_MAX
    return TrashSettings(told[TRASH_ON_SETTING] != _OFF, int(days) if known else TRASH_DAYS_DEFAULT)


async def save_trash_settings(db: AsyncSession, new: TrashSettings, replaces: TrashSettings) -> bool:
    """Save these in place of those the page showed, ``False`` when others were saved since."""
    # Of two administrators at the same instant, the second is told: no row to hold while nobody saved any.
    await lock_until_commit(db, LOCK_DUPLICATE_TRASH)
    if await get_trash_settings(db) != replaces:
        return False
    await set_settings_map(db, {TRASH_ON_SETTING: _ON if new.on else _OFF, TRASH_DAYS_SETTING: str(new.days)})
    return True
