"""Orchestration: full Jellystats import + targeted purge."""
import logging
from datetime import datetime, timezone

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import IMPORTED_SESSION_KEY_PREFIXES
from models.playback_stats import PlaybackSession
from services.portal.gdpr_erased import load_erased_identities

from ._activity import _import_playback_activity, activity_key
from ._already_here import PlaysHere
from ._blocks import ACTIVITY, PLUGIN, _extract_blocks
from ._enrich import _enrich_usernames, _migrate_library_names
from ._libraries import _build_item_to_library, _import_libraries
from ._plugin import _import_plugin_reporting, plugin_key

logger = logging.getLogger("mediakeeper.stats.import")


async def import_jellystats_backup(db: AsyncSession, data: dict | list) -> dict:
    """
    Importe un backup Jellystats JSON in les tables Mediakeeper.
    - jf_playback_activity → playback_sessions
    - jf_libraries → library_cache
    Leaves out what is here already: the entries of an earlier import, by their id, and the
    plays MediaKeeper has from its own measure or from the other list (``PlaysHere``).
    """
    report = {
        "playback_imported": 0,
        "playback_skipped": 0,
        "playback_errors": 0,
        "libraries_imported": 0,
        "libraries_skipped": 0,
    }

    now = datetime.now(timezone.utc)

    jf_libraries = _extract_blocks(data, "jf_libraries")
    await _import_libraries(db, jf_libraries, report, now)

    jf_lib_items = _extract_blocks(data, "jf_library_items")
    jf_lib_episodes = _extract_blocks(data, "jf_library_episodes")
    item_to_library = _build_item_to_library(jf_libraries, jf_lib_items, jf_lib_episodes)

    existing_keys_res = await db.execute(select(PlaybackSession.session_key))
    existing_keys = {r[0] for r in existing_keys_res.all()}
    jf_activity, jf_plugin = _extract_blocks(data, ACTIVITY), _extract_blocks(data, PLUGIN)
    here = await PlaysHere.load(db, {activity_key(e) for e in jf_activity} | {plugin_key(e) for e in jf_plugin})
    erased = await load_erased_identities(db)

    await _import_playback_activity(db, jf_activity, existing_keys, here, erased, item_to_library, report, now)

    jf_users = _extract_blocks(data, "jf_users")
    # This list names nobody.
    names = {user.get("Id"): user.get("Name") for user in jf_users}
    await _import_plugin_reporting(db, jf_plugin, existing_keys, here, erased, item_to_library, names, report, now)

    await _enrich_usernames(db, jf_users, erased)
    await _migrate_library_names(db, item_to_library, report)

    await db.commit()
    logger.info("Jellystats import complete: %s", report)
    return report


async def purge_jellystats_import(db: AsyncSession) -> dict:
    """
    Delete ONLY the data imported from Jellystats.
    Identified by session_key starting with 'js_' or 'jsplugin_'.
    Does NOT touch the data collected natively by Mediakeeper.
    """
    # Escaped: in a LIKE, the "_" of "js_" would stand for the "p" of "jsplugin_" too.
    from_activity, from_plugin = (
        PlaybackSession.session_key.startswith(prefix, autoescape=True) for prefix in IMPORTED_SESSION_KEY_PREFIXES
    )
    count_js = await db.execute(select(func.count(PlaybackSession.id)).where(from_activity))
    count_plugin = await db.execute(select(func.count(PlaybackSession.id)).where(from_plugin))
    total_js = count_js.scalar() or 0
    total_plugin = count_plugin.scalar() or 0

    await db.execute(
        delete(PlaybackSession).where(or_(from_activity, from_plugin))
    )

    # library_cache is untouched: it is refreshed by the periodic task.
    await db.commit()
    logger.info("Jellystats purge: %s playback + %s plugin removed", total_js, total_plugin)
    return {
        "purged_playback": total_js,
        "purged_plugin": total_plugin,
        "total_purged": total_js + total_plugin,
    }
