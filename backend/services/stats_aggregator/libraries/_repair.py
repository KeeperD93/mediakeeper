"""Give the plays that name no real library the one they belong to.

A play can bear the name of a sub-folder (``Archives``), the one its library bore before, or none.
Shared by the manual ``/api/stats/migrate/library-names`` endpoint and the periodic library-cache
refresh.
"""
import logging
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from itertools import batched

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from models.playback_stats import LibraryCache, PlaybackCompletion, PlaybackSession
from services.settings import get_active_media_source

from .._helpers import _names_shown_as

logger = logging.getLogger("mediakeeper.stats.aggregator")

# Titles asked about between two commits: what was learnt is not lost with the rest.
_WRITTEN_AT_ONCE = 100
# A title the media server places in no library is asked about less and less, up to once a day.
_FIRST_WAIT_SECONDS, _LONGEST_WAIT_SECONDS = 3600, 24 * 3600
_waits: dict[str, tuple[float, int]] = {}  # item id -> (asked again from, how long it waited)


async def follow_new_names(db: AsyncSession, names: Mapping[str, str]) -> None:
    """Have the plays of a library bear the name it has, without asking the media server about each: the
    page would show none of them until then. ``names``: by library id, before they are written down.
    The caller commits."""
    before = dict((await db.execute(select(LibraryCache.lib_id, LibraryCache.name))).tuples().all())
    borne = Counter([*before.values(), *names.values()])
    # Recorded before the id was kept, or in a library made again since, a play only has a name to go by.
    only_named = or_(PlaybackSession.library_id.is_(None), PlaybackSession.library_id.not_in({*before, *names}))
    for lib_id, name in sorted(names.items()):
        # Renamed just now or not: the collector goes on giving the old name to the titles it remembers.
        its_own = and_(PlaybackSession.library_id == lib_id, PlaybackSession.library_name.is_distinct_from(name))
        old = before.get(lib_id, name)
        # Unless another library can bear that name.
        if old != name and borne[old] == 1:
            its_own = or_(its_own, and_(only_named, PlaybackSession.library_name.in_(await _names_shown_as(db, old))))
        # An id it had before stays: an XP bonus can have been limited to that library.
        the_id = func.coalesce(PlaybackSession.library_id, lib_id)
        await db.execute(update(PlaybackSession).where(its_own).values(library_name=name, library_id=the_id))


async def repair_library_names(db: AsyncSession, collect_details: bool = False) -> dict:
    """Ask the media server for the library of the plays whose ``library_name`` is missing or not a
    real one (a sub-folder / slug), and write its true CollectionFolder name.

    Idempotent: rows already on a valid library name are skipped, so once the
    collector writes correct names the steady state costs no Emby calls (and a
    fresh install with no history is a no-op).

    A title is asked about once, whatever the number of its plays, and only plays that
    map to a real library are stamped; a raw sub-folder fallback is counted "unresolved"
    and never written (it would persist a wrong slug and never converge).
    ``collect_details`` asks about every title, however lately it was, and additionally
    returns a per-play ``details`` list — migrated plays, and unresolved ones with the
    raw ancestry so the admin can see why no library was found.

    Each play also carries its library's own id, and the titles counted as watched
    are realigned on the play they come from, so a renamed library keeps its
    history on both tables.
    """
    from services.stats_collector import _emby_admin_user_id, _normalize_library_name

    source = await get_active_media_source(db)
    if not source or source.get("source") not in ("emby", "jellyfin"):
        return {"error": "no_active_media_source"}
    url = source.get("url", "").rstrip("/")
    api_key = source.get("api_key", "")
    if not url or not api_key:
        return {"error": "missing_url_or_api_key"}

    # Real Emby library names + the alias map the resolver uses to canonicalise
    # a folder ancestor when no CollectionFolder is found.
    library_rows = (await db.execute(select(LibraryCache.lib_id, LibraryCache.name))).all()
    valid_names = {r.name for r in library_rows if r.name}
    library_aliases = {
        "by_id": {str(r.lib_id): r.name for r in library_rows if r.lib_id and r.name},
        "by_name": {_normalize_library_name(r.name): r.name for r in library_rows if r.name},
    }

    misplaced = PlaybackSession.library_name.is_(None)
    if valid_names:
        misplaced = or_(misplaced, PlaybackSession.library_name.not_in(valid_names))
    plays: dict[str, list[str]] = defaultdict(list)  # item id -> how each of its plays names it
    for item_id, item_name in await db.execute(
        select(PlaybackSession.item_id, PlaybackSession.item_name).where(misplaced).order_by(PlaybackSession.id)
    ):
        plays[item_id].append(item_name)
    asked = list(plays) if collect_details else _due(plays)

    # The answers can take minutes: they are awaited without a connection of the pool.
    await release_connection(db)
    # Query the ancestry as an Emby user so the virtual CollectionFolder (real
    # library name) is exposed instead of the physical folder slug. Skip the
    # /Users call when there is nothing to ask (steady state / fresh install).
    view_user_id = await _emby_admin_user_id(url, api_key) if asked else None

    counts = Counter()
    details = []
    for item_ids in batched(asked, _WRITTEN_AT_ONCE, strict=False):
        found: dict[tuple[str, str | None], list[str]] = defaultdict(list)
        for item_id in item_ids:
            said, lib_id = await _ask_about(item_id, url, api_key, view_user_id, library_aliases)
            name = said.get("library_name")
            if name:
                found[name, lib_id].append(item_id)
            _space_out(item_id, settled=name in valid_names)
            counts[said["status"]] += len(plays[item_id])
            if collect_details:
                details += [{"item_id": item_id, "item_name": item_name, **said} for item_name in plays[item_id]]
        for (name, lib_id), found_ids in found.items():
            await db.execute(
                update(PlaybackSession).where(PlaybackSession.item_id.in_(found_ids), misplaced)
                .values(library_name=name, library_id=lib_id)
            )
        await db.commit()
    aligned = await _align_completions(db)
    await db.commit()
    if counts["migrated"] or aligned:
        logger.info(
            "Library-name repair: %s re-resolved, %s unresolved, %s completions aligned",
            counts["migrated"], counts["unresolved"], aligned,
        )
    result = {
        "candidates": sum(map(len, plays.values())), "migrated": counts["migrated"],
        "unresolved": counts["unresolved"], "errors": counts["error"], "completions_aligned": aligned,
    }
    if collect_details:
        result["details"] = details
    return result


async def _ask_about(
    item_id: str, url: str, api_key: str, view_user_id: str | None, library_aliases: dict,
) -> tuple[dict, str | None]:
    """What to say of a title, with its ``library_name`` once it is placed, and the id of that library."""
    from services.stats_collector import _fetch_ancestors, _match_library_name

    try:
        ancestors = await _fetch_ancestors(item_id, url, api_key, view_user_id) or []
        name, lib_id, resolved = _match_library_name(ancestors, library_aliases)
    except Exception:
        logger.warning("Library-name repair failed for item %s", item_id, exc_info=True)
        return {"status": "error"}, None
    if resolved and name:
        return {"status": "migrated", "library_name": name}, lib_id
    return {
        "status": "unresolved", "fallback": name,
        "ancestors": [{"type": a.get("Type"), "name": a.get("Name")} for a in ancestors],
    }, None


def _due(item_ids: Iterable[str]) -> list[str]:
    now = time.monotonic()
    return [item_id for item_id in item_ids if _waits.get(item_id, (0, 0))[0] <= now]


def _space_out(item_id: str, *, settled: bool) -> None:
    _, waited = _waits.pop(item_id, (0, 0))
    if not settled:
        wait = min(max(waited * 2, _FIRST_WAIT_SECONDS), _LONGEST_WAIT_SECONDS)
        _waits[item_id] = (time.monotonic() + wait, wait)


async def _align_completions(db: AsyncSession) -> int:
    """Put on each title counted as watched the library its own play now carries.

    A completion is a copy of its play, so it heals from there instead of asking
    the media server again: the rows left on a name a rename moved, and those
    recorded before the id was kept, both converge. The caller commits.
    """
    rows = (await db.execute(
        select(PlaybackCompletion, PlaybackSession.library_name, PlaybackSession.library_id)
        .join(PlaybackSession, PlaybackSession.id == PlaybackCompletion.session_id)
        .where(or_(
            PlaybackCompletion.library_name.is_distinct_from(PlaybackSession.library_name),
            PlaybackCompletion.library_id.is_distinct_from(PlaybackSession.library_id),
        ))
    )).all()
    for done, name, lib_id in rows:
        done.library_name, done.library_id = name, lib_id
    return len(rows)
