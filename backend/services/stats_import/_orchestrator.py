"""Orchestration: full Jellystats import + targeted purge."""
import logging
from datetime import datetime, timezone

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_HISTORY_IMPORT
from constants.playback import IMPORTED_SESSION_KEY_PREFIXES
from core.database import lock_until_commit
from models.playback_stats import PlaybackSession
from services.portal.erased_plays import note_erased_plays
from services.portal.gdpr_erased import load_erased_identities
from services.portal.recalc_awaited import (
    forget_imported_history,
    note_imported_history,
)

from ._activity import (
    _import_playback_activity,
    activity_key,
    first_hand_plays,
    is_copied,
)
from ._already_here import HoursRecorded, breathe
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
    days on which something was recorded otherwise (``HoursRecorded``).
    One at a time: sent again while it works, the same backup waits, then finds everything here.
    """
    await lock_until_commit(db, LOCK_HISTORY_IMPORT)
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
    # What an earlier import took from the second list keeps its days: the first may tell them too.
    recorded = await HoursRecorded.load(db, but={activity_key(e) for e in jf_activity if not is_copied(e)})
    # A copy says less than its original, not even whether it was a song.
    originals = {plugin_key(e) for e in jf_plugin}
    jf_activity = [e for e in jf_activity if not (is_copied(e) and f"jsplugin_{e.get('Id')}" in originals)]
    # The other tool took from elsewhere the days it had not watched itself.
    or_first_hand = recorded.copy()
    for count, (start, end) in enumerate(first_hand_plays(jf_activity, now)):
        await breathe(count)
        or_first_hand.add(start, end)
    erased = await load_erased_identities(db)

    await _import_playback_activity(
        db, jf_activity, existing_keys, recorded, or_first_hand, erased, item_to_library, report, now,
    )
    await _import_plugin_reporting(db, jf_plugin, existing_keys, or_first_hand, erased, item_to_library, report, now)

    jf_users = _extract_blocks(data, "jf_users")
    await _enrich_usernames(db, jf_users, erased)
    await _migrate_library_names(db, item_to_library, report)
    if report["playback_imported"] or report["plugin_imported"]:
        await note_imported_history(db, now)

    await db.commit()
    logger.info("Jellystats import complete: %s", report)
    return report


async def purge_jellystats_import(db: AsyncSession, *, admin_user_id: int | None = None) -> dict:
    """
    Delete ONLY the data imported from Jellystats.
    Identified by session_key starting with 'js_' or 'jsplugin_'.
    Does NOT touch the data collected natively by Mediakeeper.
    """
    # An import at work would bring its plays after this has looked for them.
    await lock_until_commit(db, LOCK_HISTORY_IMPORT)
    # Escaped: in a LIKE, the "_" of "js_" would stand for the "p" of "jsplugin_" too.
    from_activity, from_plugin = (
        PlaybackSession.session_key.startswith(prefix, autoescape=True) for prefix in IMPORTED_SESSION_KEY_PREFIXES
    )
    count_js = await db.execute(select(func.count(PlaybackSession.id)).where(from_activity))
    count_plugin = await db.execute(select(func.count(PlaybackSession.id)).where(from_plugin))
    total_js = count_js.scalar() or 0
    total_plugin = count_plugin.scalar() or 0

    imported = or_(from_activity, from_plugin)
    await note_erased_plays(db, imported, admin_user_id=admin_user_id)
    await db.execute(delete(PlaybackSession).where(imported))
    await forget_imported_history(db)

    # library_cache is untouched: it is refreshed by the periodic task.
    await db.commit()
    logger.info("Jellystats purge: %s playback + %s plugin removed", total_js, total_plugin)
    return {
        "purged_playback": total_js,
        "purged_plugin": total_plugin,
        "total_purged": total_js + total_plugin,
    }
