"""What a recalculation launched now would miss: what the admin looks at before."""
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from services.instance_time import get_instance_zone, zone_is_chosen
from services.portal.emby_index import count_gone_to_ask, count_watched_to_ask
from services.portal.maintenance import is_maintenance_enabled
from services.portal.named_series import count_series_to_find
from services.portal.trophy_rules import are_known, load_libraries, scan_stands
from services.stats_aggregator import count_languages_to_settle
from services.tmdb import _get_tmdb_key
from services.watchlist_scanner import get_scan_results


async def load_readiness(db: AsyncSession) -> dict:
    """The first two are what applying is refused without. What the others lack, no trophy is taken back for: those
    concerned are not reviewed, and the next one can. ``None``: nobody can tell yet."""
    libraries, to_find = await load_libraries(db), await count_series_to_find(db)
    to_ask = await count_gone_to_ask(db)
    return {
        "zone_chosen": zone_is_chosen(await get_instance_zone(db)),
        "portal_closed": await is_maintenance_enabled(db),
        "libraries_known": bool(libraries) and are_known(libraries),
        # Without its key, nothing of TMDB will ever come.
        "has_tmdb": bool(await _get_tmdb_key(db)),
        "series_scanned": scan_stands(await get_scan_results(db), datetime.now(UTC)),
        "watched_left": await count_watched_to_ask(db),
        "languages_left": await count_languages_to_settle(db),
        # A series found by its name is then asked about by its number.
        "gone_series_left": None if to_find is None or to_ask is None else to_find + to_ask,
    }
