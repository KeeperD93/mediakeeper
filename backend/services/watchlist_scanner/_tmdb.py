"""TMDB access for the watchlist (series + seasons) with TTL cache."""
import asyncio
import logging
import time
from collections.abc import Callable, Hashable, Iterable

from constants.tmdb_status import SILENCES_BEFORE_STOPPING
from core.http_client import get_external_client
from services.tmdb import _get_tmdb_key, seconds_to_wait

logger = logging.getLogger("mediakeeper.watchlist.scanner")

TMDB_BASE = "https://api.themoviedb.org/3"

# Cache keyed by (tmdb_id, lang) / (tmdb_id, season, lang) so the same
# series can be cached in several languages side by side.
_tmdb_series_cache: dict[tuple[int, str], tuple[float, dict]] = {}
_tmdb_season_cache: dict[tuple[int, int, str], tuple[float, dict]] = {}
_TMDB_CACHE_TTL = 6 * 3600

# The scanner fetches in the default language; consumers (e.g. the dashboard
# "upcoming" widget) re-resolve display fields per viewer locale.
DEFAULT_TMDB_LANG = "fr-FR"
TMDB_LANG_BY_LOCALE = {"fr": "fr-FR", "en": "en-US"}


class TmdbSilent(Exception):
    """TMDB did not say, which is not the same as "it knows no such title".

    Only raised below when ``strict=True``: a scan that takes one for the other
    forgets the episodes to come.
    """


class Turns:
    """Asking TMDB about many titles, one after the other. Silent about a few in a row it is down, and
    each of the others would wait for it in vain.

    ``unanswered``, that the caller keeps from one pass to the next: those it was silent about. They come
    last, the one asked longest ago first, or a few it never answers about would stop every pass there."""

    def __init__(self, unanswered: dict[Hashable, None]) -> None:
        self._unanswered = unanswered
        self._before = {key: rank for rank, key in enumerate(unanswered)}
        self._in_a_row = 0
        self._was_heard = False
        self.is_down = False

    def in_order[T](self, items: Iterable[T], key: Callable[[T], Hashable]) -> list[T]:
        return sorted(items, key=lambda item: self._before.get(key(item), -1))

    def heard(self, key: Hashable) -> None:
        self._in_a_row, self._was_heard = 0, True
        self._unanswered.pop(key, None)

    def silent(self, key: Hashable) -> bool:
        """Whether to stop there."""
        self._unanswered.pop(key, None)
        self._unanswered[key] = None
        self._in_a_row += 1
        # Down, or only silent about those it never answers about: all the others had their turn then.
        self.is_down = key not in self._before or not self._was_heard
        return self._in_a_row >= SILENCES_BEFORE_STOPPING


def _h(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}", "accept": "application/json"}


def _get_cached_tmdb_entry(cache: dict, key):
    entry = cache.get(key)
    if not entry:
        return None
    cached_at, data = entry
    if time.time() - cached_at >= _TMDB_CACHE_TTL:
        cache.pop(key, None)
        return None
    return data


async def ask_tmdb(
    db, path: str, lang: str = DEFAULT_TMDB_LANG, *, strict: bool, patient: bool = False, **params: str,
) -> dict | None:
    """``None`` when TMDB has nothing there, and when it did not answer unless ``strict``. ``patient``: asked too much at
    once, TMDB is asked again after the wait it wants, which no page should have to stand. What a question asks goes in
    ``params``: written in the path, it would be lost."""
    ak = await _get_tmdb_key(db)
    if ak:
        try:
            for again in (patient, False):
                r = await get_external_client().get(f"{TMDB_BASE}{path}", params={"language": lang, **params}, headers=_h(ak), timeout=10.0)
                if r.status_code != 429 or not again:
                    break
                await asyncio.sleep(seconds_to_wait(r))
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return None
        except Exception as e:
            logger.error("[WATCHLIST] TMDB %s (%s): %s", path, lang, e)
    if strict:
        raise TmdbSilent
    return None


async def _tmdb_series(db, tmdb_id, lang=DEFAULT_TMDB_LANG, *, strict=False):
    cache_key = (tmdb_id, lang)
    data = _get_cached_tmdb_entry(_tmdb_series_cache, cache_key)
    if not data and (data := await ask_tmdb(db, f"/tv/{tmdb_id}", lang, strict=strict, patient=strict)):
        _tmdb_series_cache[cache_key] = (time.time(), data)
    return data


async def _tmdb_season(db, tmdb_id, sn, lang=DEFAULT_TMDB_LANG, *, strict=False):
    cache_key = (tmdb_id, sn, lang)
    data = _get_cached_tmdb_entry(_tmdb_season_cache, cache_key)
    if not data and (data := await ask_tmdb(db, f"/tv/{tmdb_id}/season/{sn}", lang, strict=strict, patient=strict)):
        _tmdb_season_cache[cache_key] = (time.time(), data)
    return data
