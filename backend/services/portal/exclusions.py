"""
Shared exclusion filters for Portal stats + XP.

Reuses the same exclusion list (stats.exclusions setting) as the main
Statistics module so content blacklisted from stats is also excluded
from XP grants, profile stats, leaderboards, and achievements.
"""
import json as _json

from sqlalchemy import ColumnElement
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from core.any_alphabet import holds, lowered
from models.playback_stats import PlaybackSession
from services.settings import get_setting


async def load_exclusion_entries(db: AsyncSession) -> list[dict]:
    """Read and parse the ``stats.exclusions`` setting.

    Centralized so ``title_filters`` and ``is_excluded`` stay aligned with
    the same source of truth (item-name blacklist edited by admins on the
    Stats page).
    """
    raw = await get_setting(db, "stats.exclusions")
    if not raw:
        return []
    try:
        parsed = _json.loads(raw)
    except Exception:
        return []
    return parsed if isinstance(parsed, list) else []


def is_excluded(name: str | None, entries: list[dict]) -> bool:
    """Whether a title name falls under ``entries``, read like the SQL filters below:
    ``exact`` as is, ``contains`` ignoring case."""
    if not name:
        return False
    for exc in entries:
        value = exc.get("value", "")
        if not value:
            continue
        mode = exc.get("mode", "exact")
        if (mode == "exact" and name == value) or (mode == "contains" and lowered(value) in lowered(name)):
            return True
    return False


def title_filters(
    item_name: InstrumentedAttribute[str], entries: list[dict],
) -> list[ColumnElement[bool]]:
    """WHERE filters leaving ``entries`` out of any table that names the item it is about."""
    conditions = []
    for exc in entries:
        mode = exc.get("mode", "exact")
        value = exc.get("value", "")
        if not value:
            continue
        if mode == "exact":
            conditions.append(item_name != value)
        elif mode == "contains":
            conditions.append(~holds(item_name, value))
    return conditions


async def get_exclusion_filters(db: AsyncSession) -> list:
    """
    Build SQLAlchemy WHERE filters from the stats.exclusions setting.

    Returns a list of conditions that should be added to any query on
    PlaybackSession to exclude blacklisted content (e.g., theme songs,
    intro clips, test accounts).

    Usage:
        filters = await get_exclusion_filters(db)
        query = select(PlaybackSession).where(*filters, ...)
    """
    return title_filters(PlaybackSession.item_name, await load_exclusion_entries(db))
