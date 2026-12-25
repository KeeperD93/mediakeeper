"""Continue-watching carousel builder — extracted from ``available.py``
to stay under the 300-line rule. Episodes collapse into their parent
series so the user sees one card per show. An item is dropped only when Emby
has no image at all for it, or when its series cannot be read."""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from core.http_client import get_internal_client
from services.settings import (
    get_active_media_source,
    get_emby_public_url,
    get_emby_server_id,
)

logger = logging.getLogger("mediakeeper.portal.available")


# Emby's own Continue Watching row shows the thumbnail; the backdrop has the
# same wide shape as the 16/9 card, and the poster is the last resort.
_IMAGE_KINDS = ("Thumb", "Backdrop", "Primary")


def _image_url(item: dict, emby_id: str) -> str:
    """The image the card shows: the first one Emby really holds for that item.
    Only a tagged image is proposed — the proxy answers 404 for the others, and
    the card would show a broken picture. Empty when Emby holds none."""
    if not emby_id:
        return ""
    tags = item.get("ImageTags") or {}
    for kind in _IMAGE_KINDS:
        held = item.get("BackdropImageTags") if kind == "Backdrop" else tags.get(kind)
        if held:
            return f"/api/emby/image/{emby_id}?type={kind}"
    return ""


def _progress_percent(item: dict) -> int:
    """How far the viewer is into the item being resumed, 0-100. Emby gives the
    percentage outright on a resumable item; the ticks are the fallback."""
    user_data = item.get("UserData") or {}
    played = user_data.get("PlayedPercentage")
    if played is None:
        position = user_data.get("PlaybackPositionTicks") or 0
        runtime = item.get("RunTimeTicks") or 0
        played = (position / runtime * 100) if runtime else 0
    try:
        return max(0, min(100, round(float(played))))
    except (TypeError, ValueError):
        return 0


async def get_continue_watching(
    db: AsyncSession, emby_user_id: str | None = None, limit: int = 10,
) -> list[dict]:
    """Items in progress for one Emby user.

    Returns an empty list when no Emby user id is supplied: querying the
    server-wide ``/Items`` with the admin API key would leak every user's
    in-progress titles to the caller. Fail closed on cross-user isolation.
    """
    if not emby_user_id:
        return []
    # Lazy import to avoid a circular import with ``available`` (which
    # re-exports this function).
    from services.portal.available import _get_config

    cfg = await _get_config(db)
    if not cfg:
        return []
    url, api_key = cfg
    source = await get_active_media_source(db)
    await release_connection(db)
    public_url = get_emby_public_url(source) if source else ""
    server_id = await get_emby_server_id(source) if source else ""
    client = get_internal_client()
    headers = {"X-Emby-Token": api_key}

    try:
        params = {
            "SortBy": "DatePlayed",
            "SortOrder": "Descending",
            "Filters": "IsResumable",
            "Recursive": "true",
            "IncludeItemTypes": "Movie,Episode",
            # Ask for more raw items than we'll ship so there's enough
            # material after collapsing episodes into series.
            "Limit": str(max(limit * 4, 30)),
            "Fields": "ProviderIds,Overview,SeriesId,SeriesName,ImageTags,BackdropImageTags,UserData",
        }
        endpoint = f"{url}/Users/{emby_user_id}/Items"
        res = await client.get(endpoint, params=params, headers=headers)
        if res.status_code != 200:
            return []
        raw = res.json().get("Items", []) or []
    except Exception as e:
        logger.error("[AVAILABLE] continue watching error: %s", e)
        return []

    # Unique series ids for a single bulk fetch of series metadata.
    seen_series: set[str] = set()
    series_ids: list[str] = []
    for it in raw:
        if it.get("Type") == "Episode":
            sid = it.get("SeriesId")
            if sid and sid not in seen_series:
                seen_series.add(sid)
                series_ids.append(sid)

    series_meta: dict[str, dict] = {}
    if series_ids:
        try:
            s_res = await client.get(
                f"{url}/Items",
                params={"Ids": ",".join(series_ids), "Fields": "ProviderIds,ImageTags,BackdropImageTags"},
                headers=headers, timeout=10.0,
            )
            if s_res.status_code == 200:
                for item in s_res.json().get("Items", []):
                    series_meta[item.get("Id", "")] = item
        except Exception:  # noqa: S110 -- intentional best-effort fallback, silently degrades to default behaviour
            pass

    out: list[dict] = []
    emitted_ids: set[str] = set()
    for it in raw:
        entry = _card(it, series_meta, public_url, server_id)
        if entry is None or entry["emby_item_id"] in emitted_ids:
            continue
        emitted_ids.add(entry["emby_item_id"])
        out.append(entry)
        if len(out) >= limit:
            break
    return out


def _card(it: dict, series_meta: dict, public_url: str, server_id: str) -> dict | None:
    """One card from one resumable item: the film itself, or the series behind an
    episode. None when the row cannot show it — an unreadable series, or an item
    Emby holds no image at all for."""
    from services.portal.available import _normalize_emby

    item_type = it.get("Type", "")
    if item_type == "Movie":
        entry = _normalize_emby(it, public_url, server_id)
        entry["image_url"] = _image_url(it, it.get("Id", ""))
    elif item_type == "Episode":
        sid = it.get("SeriesId")
        meta = series_meta.get(sid or "")
        if not meta:
            return None
        entry = _normalize_emby({
            "Id": sid, "Type": "Series",
            "Name": it.get("SeriesName") or meta.get("Name", ""),
            "ProviderIds": meta.get("ProviderIds") or {},
            "ImageTags": meta.get("ImageTags") or {},
            "ProductionYear": meta.get("ProductionYear"),
            "Overview": meta.get("Overview") or "",
            "CommunityRating": meta.get("CommunityRating"),
            "PremiereDate": meta.get("PremiereDate") or "",
        }, public_url, server_id)
        entry["image_url"] = _image_url(meta, sid or "")
        # The card stands for the series; these say which episode is next.
        entry["season_number"] = it.get("ParentIndexNumber")
        entry["episode_number"] = it.get("IndexNumber")
        entry["episode_title"] = it.get("Name") or ""
    else:
        return None
    if not entry["image_url"]:
        return None
    # Always the progress of the item being resumed, never the series'.
    entry["progress_percent"] = _progress_percent(it)
    return entry
