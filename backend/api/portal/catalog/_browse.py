"""Category/platform pagination + TMDB watch-providers debug helper."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal.deps import get_current_profile, require_admin
from constants.platforms import PLATFORMS
from core.database import get_db, release_connection
from core.i18n import get_request_locale
from models.portal.profile import UserProfile
from models.user import User
from services.instance_country import get_instance_country
from services.portal import discover as disc_svc
from services.portal.admin_settings import HIDE_GENRELESS_SETTING, get_portal_flag
from services.portal.platforms import discover_platform, shown_platforms

logger = logging.getLogger("mediakeeper.api.portal.catalog")
router = APIRouter()


@router.get("/category/{category}")
async def browse_category(
    category: str,
    page: int = Query(1, ge=1, le=500),
    sort: str = Query("popularity", pattern="^(popularity|release|rating)$"),
    locale: str = Depends(get_request_locale),
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Paginated browse for a UX category (movies, series, …).

    ``recently-added`` is a playback-source concept, not a catalogue one,
    so it is NOT routed through TMDB Discover.
    """
    if category == "recently-added":
        from services.portal import available as avail_svc
        from services.portal.available_localize import localize_emby_items
        result = await avail_svc.get_recently_added_paginated(db, page=page)
        result["items"] = await localize_emby_items(db, result["items"], locale)
        return result

    if category == "watch-history":
        from services.portal.profile_stats import get_watch_history_paginated
        from services.portal.media_title_localize import localize_titles
        user, profile = up
        result = await get_watch_history_paginated(db, user, profile, page=page)
        # Episodes are already collapsed to their series name (no "S01E02"
        # to clobber), so re-resolving title via TMDB is safe per viewer.
        result["items"] = await localize_titles(db, result["items"], locale, item_key="emby_item_id")
        return result

    if category == "my-requests":
        from services.portal.profile_stats import get_my_requests_paginated
        from services.portal.media_title_localize import localize_titles
        user, _ = up
        result = await get_my_requests_paginated(db, user, page=page)
        result["items"] = await localize_titles(db, result["items"], locale)
        return result

    _, profile = up
    return await disc_svc.discover_category(
        db, category, page=page, sort=sort, language=locale,
        include_adult=not bool(profile.hide_adult),
        hide_genreless=await get_portal_flag(db, HIDE_GENRELESS_SETTING),
    )


@router.get("/platforms", dependencies=[Depends(get_current_profile)])
async def platforms(db: AsyncSession = Depends(get_db)):
    """The streaming platforms the home has a card for, in the country of the instance."""
    return {"items": await shown_platforms(db)}


@router.get("/browse-platform/{platform}")
async def browse_platform(
    platform: str,
    page: int = Query(1, ge=1, le=500),
    sort: str = Query("popularity", pattern="^(popularity|release|rating)$"),
    locale: str = Depends(get_request_locale),
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Paginated browse for a streaming platform (Netflix, Prime, …)."""
    if platform not in PLATFORMS:
        raise HTTPException(status_code=404, detail="not_found")
    _, profile = up
    return await discover_platform(
        db, platform, page, sort=sort, language=locale,
        include_adult=not bool(profile.hide_adult),
        hide_genreless=await get_portal_flag(db, HIDE_GENRELESS_SETTING),
    )


@router.get("/watch-providers")
async def watch_providers(
    region: str | None = Query(None, min_length=2, max_length=2),
    media_type: str = Query("movie", pattern="^(movie|tv)$"),
    locale: str = Depends(get_request_locale),
    up: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """
    Admin-only maintainer helper: list all TMDB watch providers for a region
    (the country of the instance by default) + media type. Gated by
    ``require_admin`` (403 ``admin_required`` otherwise) — it exists to look up provider ids, has no portal UI consumer.

    Usage: ``GET /api/portal/catalog/watch-providers?region=FR&media_type=movie``
    """
    from core.http_client import get_external_client
    from services.tmdb import TMDB_BASE, _get_tmdb_key, _tmdb_headers_sync, tmdb_language

    api_key = await _get_tmdb_key(db)
    region = region or await get_instance_country(db)
    await release_connection(db)
    try:
        client = get_external_client()
        res = await client.get(
            f"{TMDB_BASE}/watch/providers/{media_type}",
            params={"watch_region": region, "language": tmdb_language(locale)},
            headers=_tmdb_headers_sync(api_key),
        )
        if res.status_code != 200:
            return {"error": f"TMDB returned {res.status_code}", "items": []}
        results = (res.json() or {}).get("results", [])
        items = [
            {
                "provider_id": r.get("provider_id"),
                "provider_name": r.get("provider_name"),
                "display_priority": r.get("display_priorities", {}).get(region, r.get("display_priority")),
            }
            for r in results
        ]
        items.sort(key=lambda x: (x.get("display_priority") or 999, x.get("provider_name") or ""))
        return {"region": region, "media_type": media_type, "count": len(items), "items": items}
    except Exception:
        logger.exception("[catalog] watch_providers failed")
        return {"error": "watch_providers_failed", "items": []}
