"""The other ways TMDB orders the episodes of a series: by disc, by production, or as another site counts its seasons."""
import logging
import re

from services import tmdb

logger = logging.getLogger("mediakeeper.tmdb")

# An order without seasons, and one by story: their numbers are not those of a season.
_WITHOUT_SEASONS = frozenset({2, 5})
_SEASON_RE = re.compile(r"^(?:season|saison|staffel|temporada|stagione|series|s)\s*(\d{1,4})\b", re.IGNORECASE)


async def get_episode_orders(tmdb_id: int, language: str | None = None) -> list[dict] | dict:
    """The orders this series has beside the usual one, as long as they count seasons."""
    told = await _ask(f"/tv/{tmdb_id}/episode_groups", language)
    if "error" in told:
        return told
    return [
        {"id": one["id"], "name": one.get("name") or ""}
        for one in told.get("results", []) if one.get("type") not in _WITHOUT_SEASONS
    ]


async def get_episode_order(order_id: str, language: str | None = None) -> list[dict] | dict:
    """The seasons of one of these orders, each with its episodes as it counts them."""
    told = await _ask(f"/tv/episode_group/{order_id}", language)
    if "error" in told:
        return told
    return [
        {"number": _number_of(group), "episodes": _in_order(group.get("episodes", []))} for group in told.get("groups", [])
    ]


def _number_of(group: dict) -> int:
    named = _SEASON_RE.match(group.get("name") or "")
    return int(named[1]) if named else group.get("order", 0)


def _in_order(episodes: list[dict]) -> list[dict]:
    return [
        {"number": rank, "name": (one.get("name") or "").strip(), "date": one.get("air_date") or ""}
        for rank, one in enumerate(sorted(episodes, key=lambda one: one.get("order", 0)), start=1)
    ]


async def _ask(path: str, language: str | None) -> dict:
    try:
        headers = tmdb._tmdb_headers_sync(await tmdb._get_tmdb_key())
        answer = await tmdb.get_external_client().get(
            f"{tmdb.TMDB_BASE}{path}", params={"language": tmdb.tmdb_language(language)}, headers=headers,
        )
        return tmdb._answered(answer)
    except Exception:
        logger.exception("[tmdb] %s failed", path)
        return {"error": "tmdb_orders_failed"}
