"""Which streaming platforms the portal shows, and the titles of each: those of the country of the
instance, as TMDB knows them."""
import asyncio
import logging
from typing import Final

from sqlalchemy.ext.asyncio import AsyncSession

from constants.countries import FRANCE
from constants.platforms import FOREIGN_CATALOGS, PLATFORMS
from constants.tmdb_media import TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV
from core.http_client import get_external_client
from core.ttl_cache import SourceNotSet, SourceUnavailable, cached_tmdb_list
from services.instance_country import get_instance_country
from services.portal.discover_categories import discover_paginated
from services.portal.discover_lists import _tmdb_key
from services.tmdb import TMDB_BASE, _tmdb_headers_sync

logger = logging.getLogger("mediakeeper.portal.platforms")

_PROVIDERS_TTL_SECONDS: Final[int] = 24 * 3600


@cached_tmdb_list(_PROVIDERS_TTL_SECONDS)
async def _providers_in(_db: AsyncSession, country: str) -> list[int]:
    """Numbers of all that streams films or series in ``country``."""
    try:
        headers = _tmdb_headers_sync(await _tmdb_key())
        answers = await asyncio.gather(*(
            get_external_client().get(
                f"{TMDB_BASE}/watch/providers/{kind}", params={"watch_region": country}, headers=headers,
            )
            for kind in (TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV)
        ))
        if any(answer.status_code != 200 for answer in answers):
            raise SourceUnavailable(f"tmdb_status_{[answer.status_code for answer in answers]}")
        return [provider["provider_id"] for answer in answers for provider in answer.json()["results"]]
    except SourceNotSet:
        raise
    except Exception as exc:
        logger.warning("[PLATFORMS] nothing known of %s: %r", country, exc)
        raise SourceUnavailable("watch_providers") from exc


async def shown_platforms(db: AsyncSession) -> list[str]:
    """None while the country is to choose, or as long as TMDB says nothing of it. France shows its
    own meanwhile, as it always did."""
    country = await get_instance_country(db)
    here = set(await _providers_in(db, country)) if country else set()
    if not here and country != FRANCE:
        return []
    return [
        key for key, platform in PLATFORMS.items()
        if (country, key) in FOREIGN_CATALOGS
        or (platform.only_in in (None, country) and (not here or not here.isdisjoint(platform.ids)))
    ]


async def discover_platform(db: AsyncSession, key: str, page: int = 1, **options) -> dict:
    """A page of the films and series of a platform. ``options``: those of ``discover_paginated``."""
    country = await get_instance_country(db)
    platform = PLATFORMS[key]
    if not country or platform.only_in not in (None, country):
        return {"items": [], "page": page, "has_more": False}
    return await discover_paginated(db, "mixed", page, extra={
        "with_watch_providers": "|".join(str(number) for number in platform.ids),
        "watch_region": FOREIGN_CATALOGS.get((country, key), country),
    }, **options)
