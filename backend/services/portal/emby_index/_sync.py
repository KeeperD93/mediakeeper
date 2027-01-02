"""Orchestration: iterate over Emby items and apply the TMDB -> IMDB -> search cascade."""
import logging
from collections.abc import Mapping
from contextlib import suppress
from datetime import datetime
from math import inf

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from core.datetimes import to_utc
from core.http_client import get_internal_client
from services.portal.named_series import name_gone_series
from services.portal.recalc_awaited import is_recalculation_awaited
from services.settings import get_active_media_source
from services.tmdb import _get_tmdb_key
from services.watchlist_scanner import TmdbSilent, Turns

from ._enrich import MAX_TMDB_FETCHES_PER_SYNC, enrich_index
from ._index_ops import FoundTitle, record_titles
from ._match import _coerce_int, _resolve_by_imdb, _resolve_by_search
from ._outlines import outline_gone_series
from ._purge import purge_removed, recall_returned

logger = logging.getLogger("mediakeeper.portal.emby_index")

# As many items as the media server gives well within the time limit of a request.
_PAGE_SIZE = 2000
# The year of a title, for what the media server gives as one.
_YEARS = range(1800, 10_000)
# The items TMDB said nothing of the last time it was asked who they are.
_unanswered: dict = {}


def _parse_emby_date_created(value: object) -> datetime | None:
    """Best-effort parse of Emby's ``DateCreated`` payload.

    Emby commonly emits ``2023-04-12T18:30:00.0000000Z`` but a handful of
    builds drop the trailing ``Z`` or replace it with ``+00:00``; some
    older installs even return naive timestamps. We accept all three
    flavours and always return a tz-aware UTC ``datetime`` (or ``None``
    when the input is unusable). The raw value is surfaced in DEBUG
    logs only so a misformatted payload never blocks a sync run.
    """
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    # Python's ISO parser tolerates fractional seconds up to 6 digits;
    # Emby occasionally pads to 7 ("ticks"). Trim the excess so .NET's
    # extra precision doesn't trip the parse.
    if "." in text:
        head, _, tail = text.partition(".")
        frac = tail
        offset = ""
        for sep in ("+", "-"):
            idx = tail.find(sep, 1)
            if idx >= 0:
                frac = tail[:idx]
                offset = tail[idx:]
                break
        if len(frac) > 6:
            frac = frac[:6]
        text = f"{head}.{frac}{offset}"
    try:
        return to_utc(datetime.fromisoformat(text))
    except (ValueError, OverflowError):
        return None


async def _fetch_items(
    client: httpx.AsyncClient, url: str, headers: Mapping[str, str], item_type: str, recent_limit: int | None,
) -> tuple[list[dict], bool]:
    """The items of this type, page after page or the newest ones alone, then whether they are the whole library.

    A page that does not come, or an item added or removed between two of them, leaves some out: what came is
    kept, and nothing may be told gone. Each page starts again on the last item of the one before, and the total
    announced ends nothing: found elsewhere, something moved in between, whatever the server counts.
    """
    params = {
        "IncludeItemTypes": item_type,
        "Recursive": "true",
        "Fields": "ProviderIds,ProductionYear,DateCreated",
        "SortBy": "DateCreated" if recent_limit else "SortName",
        "SortOrder": "Descending" if recent_limit else "Ascending",
        "Limit": str(recent_limit or _PAGE_SIZE),
        "EnableTotalRecordCount": "true",
    }
    items: dict[str, dict] = {}
    start = announced = 0
    last, whole = None, recent_limit is None
    while True:
        problem: int | str
        try:
            res = await client.get(f"{url}/Items", params={**params, "StartIndex": str(start)}, headers=headers)
            problem = res.status_code
            payload = res.json() if problem == 200 else None
        except (httpx.RequestError, ValueError) as error:
            problem, payload = type(error).__name__, None
        if payload is None:
            logger.warning("[EMBY_INDEX] No answer for %s from %s on: %s", item_type, start, problem)
            return list(items.values()), False

        page = payload.get("Items") or []
        known = len(items)
        items.update({item["Id"]: item for item in page if item.get("Id")})
        announced = max(announced, payload.get("TotalRecordCount") or 0)
        if last and last != (page[0].get("Id") if page else None):
            whole = False
        if recent_limit or len(items) == known:
            break
        last = page[-1].get("Id")
        start += len(page) - 1

    if recent_limit is None and not (whole := whole and len(items) >= announced):
        logger.warning("[EMBY_INDEX] %s of %s %s listed, none is told gone", len(items), announced, item_type)
    return list(items.values()), whole


async def _identify(item: dict, media_type: str, tmdb_key: str) -> tuple[int | None, str | None]:
    """Its TMDB number, then how it was found: the media server gives it, else its IMDB id or its name do.
    Raises ``TmdbSilent`` when that could not be asked."""
    providers = item.get("ProviderIds") or {}
    if number := _coerce_int(providers.get("Tmdb") or providers.get("tmdb")):
        return number, "tmdb"
    if not tmdb_key:
        return None, None
    if imdb_id := providers.get("Imdb") or providers.get("imdb"):
        with suppress(TmdbSilent):  # refused for this one alone, its name still leads to it; down, its name says so
            if number := await _resolve_by_imdb(tmdb_key, imdb_id, media_type):
                return number, "imdb"
    name = item.get("Name", "")
    if name and (number := await _resolve_by_search(tmdb_key, media_type, name, item.get("ProductionYear"))):
        return number, "search"
    return None, None


async def ask_about_all_watched(db: AsyncSession) -> None:
    """Ask TMDB about every title somebody watched, then about every series that left, by its name when nothing else is
    left of it, while a full recalculation is awaited: it reads them all, and none waits for a library nobody has watched.

    It can take thousands of questions. The full scan asks no more of them than on any other day: the scheduler
    runs its heavy tasks one at a time, and serving the requests is one of them."""
    awaited, tmdb_key = await is_recalculation_awaited(db), await _get_tmdb_key(db)
    if awaited and tmdb_key:
        await enrich_index(db, tmdb_key, all_watched=True)
    await name_gone_series(db)
    if awaited and tmdb_key:
        await outline_gone_series(db, inf)


async def sync_emby_tmdb_index(db: AsyncSession, *, recent_limit: int | None = None) -> dict:
    """
    Fetch Emby library items and store their TMDB IDs.

    Each item goes through a 3-step cascade:
      1. Trust ``ProviderIds.Tmdb`` when present.
      2. Resolve via IMDB id using TMDB ``/find``.
      3. Fuzzy search TMDB by title + year.

    ``recent_limit`` switches to the cheap "recently added" mode: only the N
    newest items per type are fetched (``SortBy=DateCreated``) and neither the
    orphan purge nor the TMDB enrichment runs — both need the full library
    view. Meant to run every few minutes so freshly-added content shows up
    fast; the periodic full scan handles removals and enrichment.

    Returns a dict with per-stage counters so operators can diagnose
    which matching strategy is doing the heavy lifting.
    """
    source = await get_active_media_source(db)
    if not source or source.get("source") not in ("emby", "jellyfin"):
        return {"synced": 0, "skipped": 0, "error": "no_source"}

    url = source.get("url", "").rstrip("/")
    api_key = source.get("api_key", "")
    if not url or not api_key:
        return {"synced": 0, "skipped": 0, "error": "no_config"}

    tmdb_key = await _get_tmdb_key(db)
    await release_connection(db)

    client = get_internal_client()
    headers = {"X-Emby-Token": api_key}
    counters = {"tmdb": 0, "imdb": 0, "search": 0, "skipped": 0}
    # Track seen ids per media_type so a category that returns zero items
    # (Emby quirk, permission issue) can never trigger a wipe of the
    # other category's index rows.
    seen_by_type: dict[str, set[str]] = {"movie": set(), "tv": set()}
    purge_ok_by_type: dict[str, bool] = {"movie": False, "tv": False}

    refused = 0
    for item_type, media_type in [("Movie", "movie"), ("Series", "tv")]:
        found: list[FoundTitle] = []
        try:
            items, whole = await _fetch_items(client, url, headers, item_type, recent_limit)
            turns, match_key = Turns(_unanswered), tmdb_key
            for item in turns.in_order(items, lambda item: item["Id"]):
                emby_id = item["Id"]
                seen_by_type[media_type].add(emby_id)

                name = item.get("Name") or ""
                year = item.get("ProductionYear") if item.get("ProductionYear") in _YEARS else None
                try:
                    tmdb_id_int, matched_via = await _identify(item | {"Name": name, "ProductionYear": year}, media_type, match_key)
                except TmdbSilent as silence:
                    tmdb_id_int = matched_via = None
                    if turns.silent(emby_id):
                        logger.warning("[EMBY_INDEX] TMDB did not answer (%s): no other %s is looked for in this scan", silence, item_type)
                        match_key = ""
                else:
                    if match_key and matched_via != "tmdb":  # it was asked
                        turns.heard(emby_id)

                if not tmdb_id_int:
                    counters["skipped"] += 1
                    logger.debug("[EMBY_INDEX] skipped %s '%s' (%s) — no match", media_type, name, year)
                    continue

                date_created = _parse_emby_date_created(item.get("DateCreated"))
                found.append(FoundTitle(emby_id, tmdb_id_int, media_type, name, year, date_created))
                counters[matched_via] += 1

            # Enable purge only AFTER the whole listing has been walked
            # without exception — a partial scan would leave seen_by_type
            # incomplete and cause valid rows to be deleted as orphans.
            if whole and items:
                purge_ok_by_type[media_type] = True

        except Exception as e:
            logger.error("[EMBY_INDEX] Error syncing %s: %s", item_type, e)
        # Out of the ``try``: what came before an error is recorded as well.
        refused += await record_titles(db, found)

    await recall_returned(db)

    # Scoped per media type, and only after a listing both complete and not empty:
    # a quiet category never wipes the other.
    purged = 0
    for media_type, can_purge in purge_ok_by_type.items():
        if can_purge:
            purged += await purge_removed(db, media_type, seen_by_type[media_type])

    if recent_limit is None and tmdb_key:
        counters |= await enrich_index(db, tmdb_key)
        # With the questions it left: the titles still to ask about were waiting before.
        left = MAX_TMDB_FETCHES_PER_SYNC - counters["enriched"] - counters["left_to_enrich"]
        await outline_gone_series(db, left)

    await db.commit()
    synced = counters["tmdb"] + counters["imdb"] + counters["search"] - refused
    mode = "Recent sync" if recent_limit else "Sync"
    logger.info(
        "[EMBY_INDEX] %s done: %s synced (tmdb=%s, imdb=%s, search=%s), "
        "%s skipped, %s purged",
        mode, synced, counters["tmdb"], counters["imdb"], counters["search"],
        counters["skipped"], purged,
    )
    return {"synced": synced, "skipped": counters["skipped"], "purged": purged, **counters}
