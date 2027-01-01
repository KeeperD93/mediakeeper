"""Re-resolve stored media titles to the viewer locale (read-time).

Request / list titles are snapshots frozen in the author's language at creation,
those of the history in the language of the media server. Any serialized surface
carrying a ``tmdb_id`` + ``media_type`` re-resolves its ``title`` to the viewer's
locale via the TMDB detail endpoint, cached per ``(tmdb_id, media_type, lang)``.
What is known to be in that locale is served as-is (no call) and the input dicts
are never mutated — new dicts are returned, mirroring the watchlist localize pattern.
"""
import asyncio
import time

from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from core.i18n import normalize_locale
from services.library_languages import named_in
from services.settings import get_portal_default_language
from services.tmdb import LANGUAGE, _get_tmdb_key, get_media_detail, tmdb_language

_LOCALIZE_CONCURRENCY = 4
#: What a page waits for TMDB to name its titles: past it, those not given yet keep the name they have.
NAMES_WAIT_SECONDS = 3.0
# Titles are effectively immutable for a released item; 6h mirrors the
# watchlist TMDB cache TTL and a container restart invalidates it on top.
_CACHE_TTL_SEC = 6 * 3600
_title_cache: dict[tuple[int, str, str], tuple[float, str]] = {}

# Map a surface's media_type onto the two TMDB detail types. Surfaces use
# "movie"/"tv" (requests, lists) or "series" for tv (tickets); anything else
# (season/episode/other) has no localizable TMDB title.
_TMDB_TYPE = {"movie": "movie", "tv": "tv", "series": "tv"}


async def _localized_title(
    db: AsyncSession, media_type: str, tmdb_id: int, lang: str, locale: str
) -> str:
    """Cached localized title for one item (empty string on TMDB failure so the
    caller keeps the stored title)."""
    key = (tmdb_id, media_type, lang)
    entry = _title_cache.get(key)
    if entry and time.time() - entry[0] < _CACHE_TTL_SEC:
        return entry[1]
    # No lock on the miss path on purpose (see available_localize._localized_meta):
    # a rare concurrent miss does a redundant idempotent TMDB fetch, cheaper than
    # serialising the gather or leaking per-key locks. Errors are never cached.
    detail = await get_media_detail(media_type, tmdb_id, db, locale)
    if detail.get("error"):
        return ""
    title = detail.get("title") or ""
    _title_cache[key] = (time.time(), title)
    return title


async def _brought_in(db: AsyncSession, locale: str) -> bool:
    """Whether the titles members brought are taken to be in ``locale``. Each is in the language its
    member read, which nothing tells: a portal in that of ``TMDB_LANGUAGE`` alone takes them as they are."""
    return tmdb_language(locale) == LANGUAGE and await get_portal_default_language(db) == normalize_locale(locale)


async def localize_titles(
    db: AsyncSession, items: list[dict], locale: str, *, title_key: str = "title", item_key: str | None = None,
    within: float = NAMES_WAIT_SECONDS,
) -> list[dict]:
    """Re-resolve each item dict's title to ``locale``. The titles already in it are
    served as-is: when that is all of them, same list, no TMDB call.
    Items without a usable tmdb_id / media_type are kept untouched. ``title_key``
    is the dict field to localize (e.g. ``media_title`` for tickets), ``item_key`` the one
    that holds the id of the media server, for titles it named itself. ``within``: the
    seconds all of them can take, the titles not given by then being kept too."""
    if not items:
        return items
    lang = tmdb_language(locale)
    named = await named_in(db, locale, [it.get(item_key) for it in items] if item_key else ())
    if item_key:
        as_is = [named.has(it.get(item_key)) for it in items]
    else:
        as_is = [named.somewhere and await _brought_in(db, locale)] * len(items)
    if all(as_is):
        return items
    # No TMDB key configured -> nothing to re-resolve; serve the stored titles.
    if not await _get_tmdb_key(db):
        return items
    await release_connection(db)
    sem = asyncio.Semaphore(_LOCALIZE_CONCURRENCY)
    deadline = asyncio.get_running_loop().time() + within

    async def _one(it: dict, kept: bool) -> dict:
        tid = it.get("tmdb_id")
        mt = _TMDB_TYPE.get(it.get("media_type"))
        if kept or not tid or not mt:
            return it
        try:
            async with asyncio.timeout_at(deadline), sem:
                title = await _localized_title(db, mt, tid, lang, locale)
        except TimeoutError:
            return it
        return {**it, title_key: title} if title else it

    return await asyncio.gather(*(_one(it, kept) for it, kept in zip(items, as_is, strict=True)))
