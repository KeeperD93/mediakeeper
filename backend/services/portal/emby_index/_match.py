"""TMDB matching helpers : IMDB lookup + fuzzy title/year search. Both raise ``TmdbSilent`` when TMDB does not
answer: that is not a title it does not know."""
import asyncio
import re
import unicodedata

from constants.db_limits import MAX_DB_INT
from core.http_client import get_external_client
from services.tmdb import TMDB_BASE, _tmdb_headers_sync, seconds_to_wait
from services.watchlist_scanner import TmdbSilent

# Short: every other task of the queue waits behind the scan that asks.
_TMDB_TIMEOUT_SECONDS = 5.0
# It answered: nothing there, or a question it cannot read, such as an id of another shape.
_UNKNOWN = frozenset({400, 404, 422})


def _coerce_int(value) -> int | None:
    """The number of a title on TMDB, ``None`` for what cannot be one: nobody checks what is typed in the media server."""
    try:
        number = int(value or 0)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if 0 < number <= MAX_DB_INT else None


def _normalise_title(title: str) -> str:
    """Lowercase + strip punctuation + collapse whitespace for fuzzy compare. An accent is one text whether it
    is written with its letter or after it, and a title made of signs alone keeps them."""
    title = unicodedata.normalize("NFC", title).lower()
    words = " ".join(re.sub(r"[^\w\s]", " ", title).split())
    return words or title.strip()


async def _ask(tmdb_key: str, path: str, params: dict[str, str]) -> dict:
    """Empty for what it does not know. Asked too much at once, it is asked again after the wait it wants."""
    try:
        for again in (True, False):
            res = await get_external_client().get(
                f"{TMDB_BASE}{path}", params=params, headers=_tmdb_headers_sync(tmdb_key), timeout=_TMDB_TIMEOUT_SECONDS,
            )
            if res.status_code != 429 or not again:
                break
            await asyncio.sleep(seconds_to_wait(res))
        if res.status_code == 200:
            return res.json() or {}
    except Exception as exc:
        raise TmdbSilent(type(exc).__name__) from exc
    if res.status_code in _UNKNOWN:
        return {}
    raise TmdbSilent(f"HTTP {res.status_code}")


async def _resolve_by_imdb(tmdb_key: str, imdb_id: str, media_type: str) -> int | None:
    """
    Resolve an IMDB id to a TMDB id via TMDB's ``/find`` endpoint.
    Returns None when the id is malformed or TMDB doesn't know it.
    """
    if not imdb_id.startswith("tt"):
        return None
    data = await _ask(tmdb_key, f"/find/{imdb_id}", {"external_source": "imdb_id"})
    results = data.get("movie_results" if media_type == "movie" else "tv_results") or []
    return _coerce_int(results[0].get("id")) if results else None


async def _resolve_by_search(
    tmdb_key: str, media_type: str, title: str, year: int | None
) -> int | None:
    """
    Last-resort TMDB search. We only accept the first hit if its title
    matches after normalisation AND its year is within ±1 (accounts for
    region-specific release offsets). Anything looser risks false
    positives and is not worth the trouble.
    """
    params = {"query": unicodedata.normalize("NFC", title)}
    if year:
        params["year" if media_type == "movie" else "first_air_date_year"] = str(year)
    found = await _ask(tmdb_key, "/search/movie" if media_type == "movie" else "/search/tv", params)

    norm_target = _normalise_title(title)
    for candidate in (found.get("results") or [])[:5]:
        cand_title = candidate.get("title") or candidate.get("name") or ""
        orig_title = candidate.get("original_title") or candidate.get("original_name") or ""
        cand_date = candidate.get("release_date") or candidate.get("first_air_date") or ""
        cand_year = int(cand_date[:4]) if cand_date[:4].isdigit() else None

        title_ok = (
            _normalise_title(cand_title) == norm_target
            or _normalise_title(orig_title) == norm_target
        )
        year_ok = (not year) or (cand_year and abs(cand_year - year) <= 1)

        if title_ok and year_ok:
            return _coerce_int(candidate.get("id"))
    return None
