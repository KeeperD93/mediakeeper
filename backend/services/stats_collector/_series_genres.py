"""Genres of an episode's series, read from Emby when the session carries none.

Emby leaves ``NowPlayingItem.Genres`` empty on an episode: the genres are carried
by the series. Without this lookup every episode is stored with no genre at all,
so series never count for the genre trophies, the favourite genres of a profile
or the per-genre statistics.
"""
import logging

from core.http_client import get_internal_client

from ._cache import _cache_series_genres, _series_genre_cache
from ._metadata import genres

logger = logging.getLogger("mediakeeper.stats.collector")

_EPISODE = "Episode"
_EMBY_TIMEOUT_SECONDS = 5.0


async def _fetch_series_genres(series_id: str, url: str, api_key: str) -> str | None:
    """Comma-joined genres of one Emby series.

    Returns ``""`` when Emby answered and the series has no genre — a real answer,
    worth caching so the series is never queried again — and ``None`` when the
    call itself failed, which is never cached so the next poll retries.
    """
    if not series_id or not url:
        return None
    try:
        client = get_internal_client()
        res = await client.get(
            f"{url}/Items",
            params={"Ids": series_id, "Fields": "Genres"},
            headers={"X-Emby-Token": api_key},
            timeout=_EMBY_TIMEOUT_SECONDS,
        )
        if res.status_code != 200:
            return None
        items = res.json().get("Items", [])
        if not items:  # the series is gone from Emby: no answer about its genres
            return None
        return genres(items[0]) or ""
    except Exception as e:
        logger.warning("Error _fetch_series_genres(%s): %s", series_id, e)
        return None


async def episode_genres(now_playing: dict, url: str, api_key: str) -> str | None:
    """Genres an episode borrows from its series, or None for anything else.

    Cached by series id: a series is read from Emby once, however many episodes
    of it are played. A series Emby reports without any genre is cached as such,
    so a genre-less series costs one call and not one per poll.
    """
    if now_playing.get("Type") != _EPISODE:
        return None
    series_id = str(now_playing.get("SeriesId") or "")
    if not series_id:
        return None
    if series_id in _series_genre_cache:
        return _series_genre_cache[series_id] or None

    found = await _fetch_series_genres(series_id, url, api_key)
    if found is None:  # the call failed — retry on the next poll
        return None
    _cache_series_genres(series_id, found)
    return found or None
