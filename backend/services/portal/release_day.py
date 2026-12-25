"""The day a film comes out where this instance is, as TMDB knows it."""
import logging
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Final, cast

from sqlalchemy.ext.asyncio import AsyncSession

from core.http_client import get_external_client
from services.instance_time import get_instance_zone, to_local
from services.portal.discover_filters import LANGUAGE_TO_REGION
from services.settings import get_portal_default_language
from services.tmdb import TMDB_BASE, _tmdb_headers_sync

logger = logging.getLogger("mediakeeper.portal.release_day")

# What TMDB calls a premiere: a showing for guests, long before anybody else can see the film.
_PREMIERE: Final[int] = 1
# Where TMDB says so, a film with no date is not one still to come.
_SETTLED: Final[frozenset[str]] = frozenset({"Released", "Canceled"})
# Short: a slow TMDB only puts the question off.
_TMDB_TIMEOUT_SECONDS: Final[float] = 5.0


async def instance_region(db: AsyncSession) -> str:
    """The country of the instance: the one of the language its portal speaks."""
    language = await get_portal_default_language(db)
    return LANGUAGE_TO_REGION.get(language, language.upper())


async def instance_today(db: AsyncSession) -> date:
    return cast(datetime, to_local(datetime.now(UTC), await get_instance_zone(db))).date()


def _day(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def release_day(film: Mapping, region: str) -> date | None:
    """The first day anybody can see it in ``region``, else the first anywhere; none when TMDB
    knows of no date. ``film``: its TMDB details, ``release_dates`` included."""
    here = [
        day
        for country in (film.get("release_dates") or {}).get("results") or []
        if country.get("iso_3166_1") == region
        for release in country.get("release_dates") or []
        if release.get("type") != _PREMIERE and (day := _day(release.get("release_date")))
    ]
    return min(here, default=None) or _day(film.get("release_date"))


def is_to_come(film: Mapping, day: date | None, today: date) -> bool:
    """Whether the film is not out yet, given the ``release_day`` it has."""
    return day > today if day else film.get("status") not in _SETTLED


async def ask_for_dates(tmdb_key: str, tmdb_id: int) -> dict | None:
    """What ``release_day`` reads of a film, empty for one TMDB does not know; ``None`` when it did
    not answer."""
    try:
        answer = await get_external_client().get(
            f"{TMDB_BASE}/movie/{tmdb_id}", params={"append_to_response": "release_dates"},
            headers=_tmdb_headers_sync(tmdb_key), timeout=_TMDB_TIMEOUT_SECONDS,
        )
        if answer.status_code == 200:
            return answer.json() or {}
        if answer.status_code == 404:
            return {}
        logger.warning("[RELEASES] TMDB answered %s for film %s", answer.status_code, tmdb_id)
    except Exception as exc:
        logger.warning("[RELEASES] TMDB did not answer for film %s: %r", tmdb_id, exc)
    return None
