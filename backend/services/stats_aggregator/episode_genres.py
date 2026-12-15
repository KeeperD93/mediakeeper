"""Fill in the genres of the episodes already stored without any.

The collector reads the genres of a series for the episodes it records, but
every episode stored before that is held with no genre at all. This walks that
history once: the episodes are sent to Emby in batches to learn which series
they belong to, then each series' genres are read and stamped on all of its
rows. An episode Emby no longer holds falls back to its stored series name.

Shared by the manual ``/api/stats/migrate/episode-genres`` endpoint and the
periodic library-cache pass, and idempotent: once a row carries its genres it is
never a candidate again, so the steady state costs no Emby call at all.
"""
import logging

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.http_client import get_internal_client
from models.playback_stats import PlaybackSession
from services.settings import get_active_media_source

logger = logging.getLogger("mediakeeper.stats.aggregator")

_EPISODE = "Episode"
_EMBY_TIMEOUT_SECONDS = 10.0
# Episode ids asked for in one Emby call: 50 keeps the query string well under
# the length a reverse proxy may refuse.
_BATCH_SIZE = 50
# Namesakes of a series to look at before giving up on an exact name match.
_NAME_SEARCH_LIMIT = 5


async def _series_of_episodes(item_ids: list[str], url: str, api_key: str) -> dict[str, str]:
    """Series id of each episode id, in batches. An episode Emby no longer holds
    is simply absent from the answer."""
    found: dict[str, str] = {}
    client = get_internal_client()
    for start in range(0, len(item_ids), _BATCH_SIZE):
        batch = item_ids[start:start + _BATCH_SIZE]
        res = await client.get(
            f"{url}/Items",
            params={"Ids": ",".join(batch), "Fields": "SeriesId"},
            headers={"X-Emby-Token": api_key},
            timeout=_EMBY_TIMEOUT_SECONDS,
        )
        if res.status_code != 200:
            logger.warning("Episode-genre repair: Emby answered %s for a batch", res.status_code)
            continue
        for item in res.json().get("Items", []):
            episode_id, series_id = str(item.get("Id") or ""), str(item.get("SeriesId") or "")
            if episode_id and series_id:
                found[episode_id] = series_id
    return found


async def _genres_by_series_name(name: str, url: str, api_key: str) -> str | None:
    """Genres of the series called exactly ``name``, for an episode Emby has
    dropped. Only an exact name (case aside) is accepted: a search term alone
    would hand back a namesake's genres."""
    from services.stats_collector import genres

    client = get_internal_client()
    res = await client.get(
        f"{url}/Items",
        params={
            "SearchTerm": name,
            "IncludeItemTypes": "Series",
            "Recursive": "true",
            "Limit": _NAME_SEARCH_LIMIT,
            "Fields": "Genres",
        },
        headers={"X-Emby-Token": api_key},
        timeout=_EMBY_TIMEOUT_SECONDS,
    )
    if res.status_code != 200:
        return None
    wanted = name.strip().casefold()
    for item in res.json().get("Items", []):
        if str(item.get("Name") or "").strip().casefold() == wanted:
            return genres(item)
    return None


async def _genres_for_row(
    row: PlaybackSession,
    series_of: dict[str, str],
    url: str,
    api_key: str,
    by_series: dict[str, str | None],
    by_name: dict[str, str | None],
) -> str | None:
    """Genres for one stored episode: from its series when Emby still holds the
    episode, from the series name otherwise. Both lookups are memoised, so a
    series costs one call however many of its rows are waiting."""
    from services.stats_collector import _fetch_series_genres

    series_id = series_of.get(row.item_id or "")
    if series_id:
        if series_id not in by_series:
            by_series[series_id] = await _fetch_series_genres(series_id, url, api_key)
        return by_series[series_id]
    if row.series_name:
        if row.series_name not in by_name:
            by_name[row.series_name] = await _genres_by_series_name(row.series_name, url, api_key)
        return by_name[row.series_name]
    return None


async def repair_episode_genres(db: AsyncSession, collect_details: bool = False) -> dict:
    """Stamp the genres of its series on every episode row stored without any.

    ``collect_details`` additionally returns a per-series ``details`` list, so
    the admin can see which series were filled in and which were not found.
    """
    source = await get_active_media_source(db)
    if not source or source.get("source") not in ("emby", "jellyfin"):
        return {"error": "no_active_media_source"}
    url = source.get("url", "").rstrip("/")
    api_key = source.get("api_key", "")
    if not url or not api_key:
        return {"error": "missing_url_or_api_key"}

    rows = (await db.execute(
        select(PlaybackSession).where(
            PlaybackSession.item_type == _EPISODE,
            or_(PlaybackSession.genres.is_(None), PlaybackSession.genres == ""),
        )
    )).scalars().all()
    result = {"candidates": len(rows), "migrated": 0, "unresolved": 0, "errors": 0}
    if collect_details:
        result["details"] = []
    if not rows:
        return result

    try:
        series_of = await _series_of_episodes(
            sorted({row.item_id for row in rows if row.item_id}), url, api_key,
        )
    except Exception:
        logger.warning("Episode-genre repair: Emby unreachable while listing series", exc_info=True)
        result["errors"] = len(rows)
        return result

    found_by_row = await _fill_in(rows, series_of, url, api_key, result)
    if collect_details:
        result["details"] = _details(rows, found_by_row)
    await db.commit()
    if result["migrated"]:
        logger.info(
            "Episode-genre repair: %s rows filled in, %s left without genre",
            result["migrated"], result["unresolved"],
        )
    return result


async def _fill_in(
    rows: list[PlaybackSession],
    series_of: dict[str, str],
    url: str,
    api_key: str,
    result: dict,
) -> dict[int, str | None]:
    """Stamp the genres on every row that resolves, counting as it goes. Returns
    what was found for each row id, so the details need no further Emby call."""
    by_series: dict[str, str | None] = {}
    by_name: dict[str, str | None] = {}
    found_by_row: dict[int, str | None] = {}
    for row in rows:
        try:
            found = await _genres_for_row(row, series_of, url, api_key, by_series, by_name)
        except Exception:
            logger.warning("Episode-genre repair failed for item %s", row.item_id, exc_info=True)
            result["errors"] += 1
            continue
        found_by_row[row.id] = found
        if found:
            row.genres = found
            result["migrated"] += 1
        else:
            result["unresolved"] += 1
    return found_by_row


def _details(rows: list[PlaybackSession], found_by_row: dict[int, str | None]) -> list[dict]:
    """One line per series touched, not per row: a series holds dozens of rows."""
    seen: dict[str, dict] = {}
    for row in rows:
        name = row.series_name or row.item_name or row.item_id or ""
        if name in seen:
            seen[name]["rows"] += 1
            continue
        found = found_by_row.get(row.id)
        seen[name] = {
            "series_name": name,
            "genres": found or "",
            "status": "migrated" if found else "unresolved",
            "rows": 1,
        }
    return sorted(seen.values(), key=lambda d: (d["status"], d["series_name"]))
