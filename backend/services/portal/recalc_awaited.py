"""Whether a full recalculation is awaited: since the update, or since the history of another tool was imported."""
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from constants.full_recalc import HISTORY_IMPORTED_KEY, RECALC_AWAITED_KEY
from services.settings import get_setting, get_settings_map, set_setting


async def is_recalculation_awaited(db: AsyncSession) -> bool:
    return any((await get_settings_map(db, [RECALC_AWAITED_KEY, HISTORY_IMPORTED_KEY])).values())


async def note_imported_history(db: AsyncSession, at: datetime) -> None:
    """The first import stands: any check since may have given a trophy the day it ran. The caller commits."""
    if not await get_setting(db, HISTORY_IMPORTED_KEY):
        await set_setting(db, HISTORY_IMPORTED_KEY, at.isoformat(), commit=False)


async def forget_imported_history(db: AsyncSession) -> None:
    """Nothing of it is left. The caller commits."""
    await set_setting(db, HISTORY_IMPORTED_KEY, "", commit=False)
