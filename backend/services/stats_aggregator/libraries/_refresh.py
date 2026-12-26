"""Emby scan to refresh the `library_cache` cache (called periodically)."""
import logging
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_LIBRARIES
from constants.libraries import LISTED_COLLECTION_TYPES, SETTLED_READINGS
from core.database import insert_into, lock_until_commit, release_connection
from core.http_client import get_internal_client
from models.playback_stats import LibraryCache, PlaybackSession
from services.library_languages import ask_library_languages, keep_library_languages
from services.settings import get_active_media_source
from services.stats_collector._cache import _item_lib_cache

from ._inventory import (
    Reading,
    forget_titles,
    is_still_the_same,
    list_titles,
    start_reading,
)
from ._listing import Listing, MediaServer, fetch_counts, fetch_listing
from ._repair import follow_new_names, repair_library_names

logger = logging.getLogger("mediakeeper.stats.aggregator")


async def refresh_library_cache(db: AsyncSession) -> None:
    """``read_libraries`` for a page: an error is logged, and what was known stays."""
    try:
        await read_libraries(db)
    except Exception as e:
        # The page goes on with the same session.
        await db.rollback()
        logger.error("Error refresh_library_cache: %s", e)


async def read_libraries(db: AsyncSession) -> None:
    """Read from Emby the ``library_cache`` table and the titles of each library: every hour, and
    by a page that knows of no library yet. Raises when the media server says nothing of any."""
    source = await get_active_media_source(db)
    if not source or source.get("source") not in ("emby", "jellyfin"):
        return

    url = source.get("url", "").rstrip("/")
    api_key = source.get("api_key", "")
    if not url or not api_key:
        return

    server = MediaServer(get_internal_client(), url, {"X-Emby-Token": api_key})
    # The answers can take minutes: they are awaited without a connection of the pool.
    await release_connection(db)
    res = await server.client.get(f"{url}/Library/VirtualFolders", headers=server.headers, timeout=15.0)
    if res.status_code != 200:
        raise ConnectionError(f"the media server answered {res.status_code} to the list of its libraries")

    libraries = {library["ItemId"]: library for library in res.json() if library.get("ItemId")}
    languages = await ask_library_languages(server.client, url, server.headers, libraries)
    reading = await start_reading(db, datetime.now(UTC))
    if libraries:
        if languages is not None:
            await keep_library_languages(db, languages)
        await _let_go_of_former_libraries(db, server, libraries)
        await _keep_libraries(db, libraries)
    answered = [await _refresh_library(db, server, lib_id, reading) for lib_id in libraries]
    await forget_titles(db, reading)
    await db.commit()
    logger.info("Library cache refreshed: %s libraries", len(libraries))
    if libraries and not any(answered):
        raise ConnectionError(f"the media server said nothing of what its {len(libraries)} libraries hold")
    # Last: the media server can be asked about thousands of titles, one by one.
    await repair_library_names(db)


async def _let_go_of_former_libraries(db: AsyncSession, server: MediaServer, libraries: dict[str, dict]) -> None:
    """Those whose id is another library's by now. Their plays keep the name they have, and lose an id
    that would place them in the other."""
    known = {row.lib_id: row.name for row in await db.execute(select(LibraryCache.lib_id, LibraryCache.name))}
    names = {lib_id: library.get("Name") or "" for lib_id, library in libraries.items()}
    # One that is not known has no play yet: those of its id were made in another, deleted before.
    others = [
        lib_id for lib_id, name in names.items()
        if known.get(lib_id) != name and (lib_id not in known or not await is_still_the_same(db, server, lib_id))
    ]
    if not others:
        return
    # A page can start a pass of its own: their plays and their lines, in any order, one pass at a time.
    await lock_until_commit(db, LOCK_LIBRARIES)
    for lib_id in others:
        await db.execute(
            update(PlaybackSession).values(library_id=None)
            .where(PlaybackSession.library_id == lib_id, PlaybackSession.library_name.is_distinct_from(names[lib_id]))
        )
        if lib_id in known:
            # Under its former name only: another pass may have written the new one down since.
            await db.execute(delete(LibraryCache).where(LibraryCache.lib_id == lib_id, LibraryCache.name == known[lib_id]))
    _item_lib_cache.clear()  # Where the collector remembers a title is no more right.
    logger.info("[LIBRARIES] new, or under the id another had: %s", ", ".join(names[lib_id] for lib_id in others))


async def _keep_libraries(db: AsyncSession, libraries: dict[str, dict]) -> None:
    """The libraries there are, before any is read: one that cannot be is known to exist."""
    await lock_until_commit(db, LOCK_LIBRARIES)
    await follow_new_names(db, {lib_id: library.get("Name") or "" for lib_id, library in libraries.items()})
    upsert = insert_into(db, LibraryCache)
    await db.execute(
        upsert.on_conflict_do_update(
            index_elements=["lib_id"],
            set_={"name": upsert.excluded.name, "collection_type": upsert.excluded.collection_type},
        ),
        [
            {"lib_id": lib_id, "name": library.get("Name") or "", "collection_type": library.get("CollectionType", "unknown")}
            for lib_id, library in sorted(libraries.items())
        ],
    )
    await db.execute(delete(LibraryCache).where(LibraryCache.lib_id.not_in(libraries)))
    await db.commit()


async def _refresh_library(db: AsyncSession, server: MediaServer, lib_id: str, reading: Reading) -> bool:
    """One library, whatever happens to the others. It keeps what was known of it when the media
    server does not answer. Returns whether it did."""
    try:
        counts = await fetch_counts(server, lib_id)
        listing = await fetch_listing(server, lib_id)
        # Locked until the commit: a page opened during the pass can start another.
        row = (await db.scalars(
            select(LibraryCache).where(LibraryCache.lib_id == lib_id)
            .with_for_update().execution_options(populate_existing=True)
        )).one()
        _store_figures(row, counts, listing, reading)
        if row.collection_type in LISTED_COLLECTION_TYPES:
            await list_titles(db, row, listing, reading)
            if listing.complete:
                logger.info("[LIBRARIES] %s: %s titles, complete", row.name, len(listing.titles))
            else:
                logger.warning(
                    "[LIBRARIES] %s: %s titles, incomplete: %s ids came, announced %s",
                    row.name, len(listing.titles), len(listing.ids), listing.totals or "none",
                )
        await db.commit()
        return listing.answered or bool(counts)
    except Exception:
        await db.rollback()
        logger.warning("[LIBRARIES] library %s not refreshed, it keeps what was known", lib_id, exc_info=True)
        return False


def _store_figures(row: LibraryCache, counts: dict[str, int], listing: Listing, reading: Reading) -> None:
    if listing.answered:
        row.size_bytes, row.runtime_ticks = listing.size_bytes, listing.runtime_ticks
    if listing.answered or counts:
        row.updated_at = reading.now
    if row.complete_readings is None and listing.answered:
        # Known before its titles were listed. Holding at least as many as it was said to, it misses
        # no disk and is judged at the next reading: this one can fall while the media server fills
        # it, or skip a title when another leaves. With fewer, it waits as long as a new one.
        expected = (row.count_movies or 0) + (row.count_episodes or 0)
        row.complete_readings = SETTLED_READINGS - 2 if 0 < expected <= len(listing.ids) else 0
    for column, count in counts.items():
        # Until then, the counts of before are all that tells a disk is missing: they only go up.
        if row.complete_readings is not None or count > (getattr(row, column) or 0):
            setattr(row, column, count)
