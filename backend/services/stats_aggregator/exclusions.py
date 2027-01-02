"""Exclusions — blacklist of content excluded from stats."""
import json as _json

from sqlalchemy.ext.asyncio import AsyncSession

from services.portal.exclusions import get_exclusion_filters as _get_exclusion_filters  # noqa: F401 - used next door
from services.settings import get_setting, lock_setting, set_setting

_KEY = "stats.exclusions"


async def get_exclusions(db: AsyncSession) -> list:
    """Return the configured exclusion list."""
    raw = await get_setting(db, _KEY)
    if not raw:
        return []
    try:
        return _json.loads(raw)
    except Exception:
        return []


async def add_exclusion(db: AsyncSession, mode: str, value: str) -> list:
    """Add an exclusion (mode: 'exact' or 'contains')."""
    await lock_setting(db, _KEY)
    exclusions = await get_exclusions(db)
    if not any(exc.get("mode") == mode and exc.get("value") == value for exc in exclusions):
        exclusions.append({"mode": mode, "value": value})
    await set_setting(db, _KEY, _json.dumps(exclusions))
    return exclusions


async def remove_exclusion(db: AsyncSession, mode: str, value: str) -> list:
    """Remove the exclusion with this mode and value, wherever it now sits.

    A list shown elsewhere may be out of date, so a position could name another
    entry. An entry already gone leaves the list unchanged.
    """
    await lock_setting(db, _KEY)
    exclusions = await get_exclusions(db)
    # Entries saved before values were trimmed may still carry spaces.
    kept = [
        exc for exc in exclusions
        if not (exc.get("mode") == mode and str(exc.get("value", "")).strip() == value)
    ]
    await set_setting(db, _KEY, _json.dumps(kept))
    return kept
