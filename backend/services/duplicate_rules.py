"""The rules of the Duplicates page: they choose files to delete, the same for every administrator."""
import json
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_DUPLICATE_RULES
from core.database import lock_until_commit
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.duplicates")

RULES_SETTING = "duplicates.rules"


async def get_rules(db: AsyncSession) -> list[dict] | None:
    """``None`` while nobody saved any: a browser may still hold those of an older version."""
    raw = await get_setting(db, RULES_SETTING)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        logger.warning("[DUPLICATES] Saved rules unreadable, none applied")
        return []


async def save_rules(db: AsyncSession, rules: list[dict], replaces: list[dict] | None) -> bool:
    """Save these rules in place of those the page showed, ``False`` when others were saved since."""
    # Held until saved: of two administrators at the same instant, the second is told.
    await lock_until_commit(db, LOCK_DUPLICATE_RULES)
    if await get_rules(db) != replaces:
        await db.rollback()
        return False
    await set_setting(db, RULES_SETTING, json.dumps(rules))
    return True
