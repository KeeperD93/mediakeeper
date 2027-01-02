import asyncio
import logging
import os
import time

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from constants.tmdb_media import TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV, TMDB_MEDIA_TYPES
from core.database import release_connection
from core.http_client import get_external_client

logger = logging.getLogger("mediakeeper.tmdb")

TMDB_BASE    = "https://api.themoviedb.org/3"
LANGUAGE     = os.getenv("TMDB_LANGUAGE", "fr-FR")
_LONGEST_WAIT_SECONDS = 10

# 2-letter locale -> the TMDB region it is asked in when it names none. Generic so a new language needs at most
# one entry here (and still works via the xx-XX fallback). The viewer locale
# itself is resolved per request in core.i18n.
_TMDB_REGION = {
    "fr": "FR", "en": "US", "de": "DE", "es": "ES", "it": "IT",
    "pt": "BR", "ja": "JP", "ru": "RU", "zh": "CN", "ko": "KR", "nl": "NL",
}


def tmdb_language(locale: str | None) -> str:
    """Map a locale to a TMDB ``xx-YY`` code, with the region it names or the usual one (blank -> ``LANGUAGE``)."""
    code = (locale or "").strip().lower().replace("_", "-")
    language, region = code[:2], code[3:] if code[2:3] == "-" else ""
    if len(language) != 2 or not language.isalpha():
        return LANGUAGE
    if len(region) != 2 or not region.isalpha():
        region = _TMDB_REGION.get(language, language)
    return f"{language}-{region.upper()}"


# In-memory key cache (avoids a DB call on every request)
_cached_key: str = ""

# Per-item runtime + year cache for the Top 20 enrichment (≤ 40 entries).
# Runtime + year are immutable post-release, so a 24h TTL is safe; a
# container restart naturally invalidates the cache on top of it.
_meta_cache: dict[tuple[int, str], tuple[dict, float]] = {}
_META_TTL_SEC = 86400  # 24h — runtime/year immutable, restart-invalidated.


def invalidate_tmdb_key_cache():
    """Invalidate the TMDB key cache (call when the admin changes the key)."""
    global _cached_key
    _cached_key = ""


async def _get_tmdb_key(db: AsyncSession | None = None) -> str:
    """Fetch the TMDB key from the DB, with an env-var fallback."""
    global _cached_key
    if _cached_key:
        return _cached_key
    # 1. From the DB
    if db:
        # Deferred to avoid a circular import: services.settings -> services.tmdb (cache invalidation).
        from services.settings import get_setting
        key = await get_setting(db, "tmdb.api_key")
        if key:
            _cached_key = key
            return key
    # 2. Fallback env var
    key = os.getenv("TMDB_API_KEY", "").strip()
    if key:
        _cached_key = key
    return key


async def release_before_tmdb(db: AsyncSession) -> str:
    """Give the connection back before TMDB is asked (``release_connection``). The key is read
    first and stays in memory: nothing takes a connection again while TMDB answers."""
    api_key = await _get_tmdb_key(db)
    await release_connection(db)
    return api_key


def seconds_to_wait(refusal: httpx.Response) -> int:
    """TMDB says how long to wait once too many questions came at once, a second as a rule."""
    wait = refusal.headers.get("Retry-After") or ""
    return min(int(wait) if wait.isdigit() else 1, _LONGEST_WAIT_SECONDS)


def _tmdb_headers_sync(api_key: str) -> dict:
    """Build the TMDB headers with a provided key."""
    if not api_key:
        raise ValueError("TMDB_API_KEY not configured. Go to Settings -> Configuration -> TMDB.")
    return {
        "Authorization": f"Bearer {api_key}",
        "accept": "application/json",
    }


def _answered(res: httpx.Response) -> dict:
    """What TMDB says, nothing when it has no such title. A refusal is no answer, never an empty one."""
    if res.status_code == 404:
        return {}
    if res.status_code != 200:
        raise TmdbUnavailable(f"tmdb_status_{res.status_code}")
    return res.json()


async def _search_tmdb(media_type: str, query: str, db: AsyncSession | None = None, language: str | None = None, year: int | None = None) -> list[dict] | dict:
    """
    Generic TMDB search.
    media_type: "movie" or "tv"
    """
    api_key = await _get_tmdb_key(db)
    endpoint = "search/movie" if media_type == TMDB_MEDIA_MOVIE else "search/tv"
    title_key = "title" if media_type == TMDB_MEDIA_MOVIE else "name"
    date_key  = "release_date" if media_type == TMDB_MEDIA_MOVIE else "first_air_date"
    url_segment = TMDB_MEDIA_MOVIE if media_type == TMDB_MEDIA_MOVIE else TMDB_MEDIA_TV
    lang = tmdb_language(language)

    params: dict[str, str | int] = {"query": query, "language": lang, "page": 1}
    if year:
        # Empty/zero values would be rejected by TMDB and silently filter out
        # every result — only include the param when it's a real filter.
        year_key = "primary_release_year" if media_type == TMDB_MEDIA_MOVIE else "first_air_date_year"
        params[year_key] = year

    try:
        client = get_external_client()
        res = await client.get(
            f"{TMDB_BASE}/{endpoint}",
            params=params,
            headers=_tmdb_headers_sync(api_key),
        )
        results = _answered(res).get("results", [])[:8]

        # Language cascade: TMDB often has no localized overview for non-EN
        # locales. Backfill the blanks from a single EN search call (same
        # pattern as get_season_episodes), keyed by TMDB id.
        en_overview: dict[int, str] = {}
        if not lang.startswith("en") and any(
            not (r.get("overview") or "").strip() for r in results
        ):
            try:
                en_res = await client.get(
                    f"{TMDB_BASE}/{endpoint}",
                    params={**params, "language": "en-US"},
                    headers=_tmdb_headers_sync(api_key),
                )
                for r in en_res.json().get("results", []):
                    rid, ov = r.get("id"), (r.get("overview") or "").strip()
                    if rid is not None and ov:
                        en_overview[rid] = ov
            except Exception:
                logger.debug(
                    "[tmdb] search %s en overview fallback failed",
                    media_type, exc_info=True,
                )

        return [{
            "id":       r.get("id"),
            "title":    r.get(title_key, ""),
            "original": r.get(f"original_{title_key}", ""),
            "year":     r.get(date_key, "")[:4] if r.get(date_key) else "",
            "overview": (r.get("overview") or "").strip() or en_overview.get(r.get("id"), ""),
            "poster":   f"https://image.tmdb.org/t/p/w200{r['poster_path']}" if r.get("poster_path") else "",
            "vote":     round(r.get("vote_average", 0), 1),
            "tmdb_url": f"https://www.themoviedb.org/{url_segment}/{r.get('id')}",
            "type":     media_type,
            "genre_ids": r.get("genre_ids", []),
            "language":  r.get("original_language", ""),
        } for r in results]

    except Exception:
        logger.exception("[tmdb] search %s failed", media_type)
        return {"error": "tmdb_search_failed"}


async def search_movie(query: str, db: AsyncSession | None = None, language: str | None = None, year: int | None = None):
    """Search for a movie on TMDB."""
    return await _search_tmdb(TMDB_MEDIA_MOVIE, query, db, language=language, year=year)


async def search_tv(query: str, db: AsyncSession | None = None, language: str | None = None, year: int | None = None):
    """Search for a series on TMDB."""
    return await _search_tmdb(TMDB_MEDIA_TV, query, db, language=language, year=year)


async def get_tv_seasons(tmdb_id: int, db: AsyncSession | None = None, language: str | None = None) -> list[dict] | dict:
    """Fetch the seasons of a series."""
    api_key = await _get_tmdb_key(db)
    lang = tmdb_language(language)
    try:
        client = get_external_client()
        res = await client.get(
            f"{TMDB_BASE}/tv/{tmdb_id}",
            params={"language": lang},
            headers=_tmdb_headers_sync(api_key),
        )
        seasons = _answered(res).get("seasons", [])

        return [{
            "number":   s.get("season_number"),
            "name":     s.get("name", ""),
            "episodes": s.get("episode_count", 0),
            "date":     s.get("air_date") or "",
        } for s in seasons if s.get("season_number", 0) > 0]

    except Exception:
        logger.exception("[tmdb] get_tv_seasons failed")
        return {"error": "tmdb_seasons_failed"}


def _is_generic_episode_name(name: str, episode_number: int) -> bool:
    """Detect TMDB placeholder names like 'Episode 1' / 'Episode 12' that
    show up when a show has no translated title for the requested
    language. These aren't useful to the user so we fall back to EN."""
    if not name:
        return True
    stripped = name.strip().lower()
    # Strip accents on common FR variants
    stripped = stripped.replace("épisode", "episode")
    suffix = str(episode_number)
    return stripped == f"episode {suffix}" or stripped == f"episode {suffix:>02}"


async def get_season_episodes(tmdb_id: int, season: int, db: AsyncSession | None = None, language: str | None = None) -> list[dict] | dict:
    """Fetch the episodes of a season.

    When the requested language has no episode title (TMDB returns
    "Episode N"), we fall back to the English version to avoid
    showing an empty name or the placeholder in the request picker.
    """
    api_key = await _get_tmdb_key(db)
    lang = tmdb_language(language)
    try:
        client = get_external_client()
        res = await client.get(
            f"{TMDB_BASE}/tv/{tmdb_id}/season/{season}",
            params={"language": lang},
            headers=_tmdb_headers_sync(api_key),
        )
        episodes = _answered(res).get("episodes", [])

        # Which episodes still need a real name?
        needs_fallback = [
            e.get("episode_number") for e in episodes
            if _is_generic_episode_name(e.get("name", ""), e.get("episode_number") or 0)
        ]
        en_by_num: dict[int, str] = {}
        if needs_fallback and not lang.startswith("en"):
            try:
                en_res = await client.get(
                    f"{TMDB_BASE}/tv/{tmdb_id}/season/{season}",
                    params={"language": "en-US"},
                    headers=_tmdb_headers_sync(api_key),
                )
                en_data = en_res.json()
                for e in en_data.get("episodes", []):
                    num = e.get("episode_number")
                    if num is None:
                        continue
                    name = (e.get("name") or "").strip()
                    if name and not _is_generic_episode_name(name, num):
                        en_by_num[num] = name
            except Exception:  # noqa: S110 -- intentional best-effort fallback, silently degrades to default behaviour
                pass  # Fallback best-effort only.

        out = []
        for e in episodes:
            num = e.get("episode_number")
            name = (e.get("name") or "").strip()
            if _is_generic_episode_name(name, num or 0) and num in en_by_num:
                name = en_by_num[num]
            out.append({"number": num, "name": name, "date": e.get("air_date") or ""})
        return out

    except Exception:
        logger.exception("[tmdb] get_season_episodes failed")
        return {"error": "tmdb_episodes_failed"}


class TmdbUnavailable(Exception):
    """Raised by the adult-signal lookup when TMDB cannot be reached or
    returns an error, so a caller enforcing a content policy can fail closed
    instead of treating an unverifiable item as clean."""


class TmdbUnknownTitle(TmdbUnavailable):
    """TMDB answered, and has no such title."""


# No usable signal: no flag, no wording, and "genres" absent on purpose so
# the no-genre net stays silent on an item TMDB never answered for.
_EMPTY_ADULT_SIGNALS: dict = {
    "adult": False, "title": "", "original_title": "", "overview": "",
    "keyword_ids": frozenset(),
}


async def _title_with_keywords(
    media_type: str, tmdb_id: int, api_key: str, *, language: str | None, patient: bool,
) -> dict:
    client = get_external_client()
    for again in (patient, False):
        res = await client.get(
            f"{TMDB_BASE}/{media_type}/{tmdb_id}",
            params={"append_to_response": "keywords", **({"language": language} if language else {})},
            headers=_tmdb_headers_sync(api_key),
        )
        if res.status_code != 429 or not again:
            break
        await asyncio.sleep(seconds_to_wait(res))
    if res.status_code != 200:
        raise (TmdbUnknownTitle if res.status_code == 404 else TmdbUnavailable)(f"tmdb_status_{res.status_code}")
    return res.json() or {}


async def get_adult_signals(
    media_type: str,
    tmdb_id: int,
    db: AsyncSession | None = None,
    *,
    strict: bool = False,
    language: str | None = None,
    patient: bool = False,
) -> dict:
    """Return everything the adult-content nets need about one TMDB item.

    One request: the item itself plus its keywords (``append_to_response``),
    so the request guard costs no more than the keyword-only lookup it
    replaces. The shape matches ``discover_lists._normalize`` — ``adult``,
    ``title``, ``overview``, ``genres`` (IDs) — with ``keyword_ids`` added,
    so ``adult_filter`` can judge it like any catalog item.

    Returns empty signals when no TMDB key is configured — that is a
    permanent state (the check is simply inoperative), never a reason to
    block, even in strict mode. On a genuine TMDB error (non-200,
    transport failure) the default is also empty (fail open); pass
    ``strict=True`` to raise :class:`TmdbUnavailable` instead, so the
    adult-request guard can fail closed during a TMDB outage rather than
    silently treat an unverifiable item as clean.

    ``language``: the one its words are read in, that of TMDB by default. A summary nobody
    translated is read in English, as on the page of the title. ``patient`` waits as told,
    once, when too many questions came at once.
    """
    api_key = await _get_tmdb_key(db)
    if not api_key:
        return _EMPTY_ADULT_SIGNALS.copy()
    try:
        d = await _title_with_keywords(media_type, tmdb_id, api_key, language=language, patient=patient)
        if language and not language.startswith("en") and not (d.get("overview") or "").strip():
            english = await _title_with_keywords(media_type, tmdb_id, api_key, language="en-US", patient=patient)
            d["overview"] = english.get("overview")
        # Movies expose keywords under ``keywords``, TV shows under ``results``.
        kw_payload = d.get("keywords") or {}
        raw_kw = kw_payload.get("keywords") or kw_payload.get("results") or []
        return {
            "adult": bool(d.get("adult")),
            "title": d.get("title") or d.get("name") or "",
            "original_title": d.get("original_title") or d.get("original_name") or "",
            "overview": d.get("overview") or "",
            "genres": [
                g["id"] for g in d.get("genres") or []
                if isinstance(g, dict) and isinstance(g.get("id"), int)
            ],
            "keyword_ids": {
                k["id"] for k in raw_kw
                if isinstance(k, dict) and isinstance(k.get("id"), int)
            },
        }
    except Exception as e:
        logger.debug("[TMDB] adult signals fetch failed for %s/%s: %s", media_type, tmdb_id, e)
        if strict:
            if isinstance(e, TmdbUnavailable):
                raise
            raise TmdbUnavailable("tmdb_request_failed") from e
        return _EMPTY_ADULT_SIGNALS.copy()


async def get_media_detail(media_type: str, tmdb_id: int, db: AsyncSession | None = None, locale: str | None = None) -> dict:
    """
    Fetch the full details of a movie or series, localized to ``locale``
    (2-letter UI locale; defaults to ``LANGUAGE``). Falls back to the English
    overview when the localized one is blank so it is never left empty.
    media_type: "movie" or "tv"
    """
    api_key = await _get_tmdb_key(db)
    title_key = "title" if media_type == TMDB_MEDIA_MOVIE else "name"
    date_key = "release_date" if media_type == TMDB_MEDIA_MOVIE else "first_air_date"
    lang = tmdb_language(locale)
    try:
        client = get_external_client()
        res = await client.get(
            f"{TMDB_BASE}/{media_type}/{tmdb_id}",
            params={"language": lang},
            headers=_tmdb_headers_sync(api_key),
        )
        d = res.json()
        # Language cascade: fall back to the English overview when the
        # localized one is empty (a common TMDB gap for non-English languages).
        if not (d.get("overview") or "").strip() and not lang.startswith("en"):
            try:
                res_en = await client.get(
                    f"{TMDB_BASE}/{media_type}/{tmdb_id}",
                    params={"language": "en-US"},
                    headers=_tmdb_headers_sync(api_key),
                )
                if res_en.status_code == 200:
                    en_overview = (res_en.json().get("overview") or "").strip()
                    if en_overview:
                        d["overview"] = en_overview
            except Exception:
                logger.debug("[tmdb] get_media_detail en overview fallback failed", exc_info=True)
        result = {
            "id": d.get("id"),
            "title": d.get(title_key, ""),
            "year": d.get(date_key, "")[:4] if d.get(date_key) else "",
            "overview": d.get("overview", ""),
            "poster": f"https://image.tmdb.org/t/p/w300{d['poster_path']}" if d.get("poster_path") else "",
            "backdrop": f"https://image.tmdb.org/t/p/w780{d['backdrop_path']}" if d.get("backdrop_path") else "",
            "vote": round(d.get("vote_average", 0), 1),
            "genres": [g.get("name", "") for g in d.get("genres", [])],
            "type": media_type,
        }
        if media_type == TMDB_MEDIA_TV:
            result["seasons_count"] = d.get("number_of_seasons", 0)
            result["episodes_count"] = d.get("number_of_episodes", 0)
            result["status"] = d.get("status", "")
        else:
            result["runtime"] = d.get("runtime", 0)
        return result
    except Exception:
        logger.exception("[tmdb] get_media_detail %s/%s failed", media_type, tmdb_id)
        return {"error": "tmdb_detail_failed"}


async def get_meta_cached(
    tmdb_id: int,
    media_type: str,
    db: AsyncSession | None = None,
) -> dict:
    """Return cached {"runtime": int, "year": str} for a TMDB item.

    Used by the Top 20 enrichment to backfill rows the Emby payload does
    not carry. Misses fall through to a minimal TMDB call and are cached
    in-process; failures degrade to an empty dict so the caller can
    render the row without runtime / year.
    """
    if media_type not in TMDB_MEDIA_TYPES:
        return {}
    key = (int(tmdb_id), media_type)
    now = time.time()
    cached = _meta_cache.get(key)
    if cached and now - cached[1] < _META_TTL_SEC:
        return cached[0]
    try:
        api_key = await _get_tmdb_key(db)
        if not api_key:
            return {}
        client = get_external_client()
        res = await client.get(
            f"{TMDB_BASE}/{media_type}/{tmdb_id}",
            params={"language": LANGUAGE},
            headers=_tmdb_headers_sync(api_key),
            timeout=5.0,
        )
        if res.status_code != 200:
            return {}
        d = res.json()
        if media_type == TMDB_MEDIA_MOVIE:
            runtime = int(d.get("runtime") or 0)
            date = d.get("release_date") or ""
        else:
            eps = d.get("episode_run_time") or []
            runtime = int(eps[0]) if eps else 0
            date = d.get("first_air_date") or ""
        meta = {
            "runtime": runtime,
            "year": date[:4] if date else "",
            "vote": round(float(d.get("vote_average") or 0), 1),
        }
        _meta_cache[key] = (meta, now)
        return meta
    except Exception:
        logger.exception("[tmdb] get_meta_cached %s/%s failed", media_type, tmdb_id)
        return {}
