"""Emby helpers shared by the profile_stats modules.

Extracted from ``profile_stats_recent.py`` to keep that file under the
300-line file-size convention. The lists of the page all need to
poster-check and series-id-resolve, so the helpers live in their own
module now.
"""
import asyncio
import logging
from collections.abc import Collection

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.http_client import get_internal_client
from models.playback_stats import PlaybackSession
from services.title_evidence import plain

logger = logging.getLogger("mediakeeper.portal.profile_stats")

# How many answers of a search are read, to find the series of that very name.
_NAMESAKES = 20


async def resolve_emby_user_id(
    db: AsyncSession, user_filter,
) -> str | None:
    """Find the most-used Emby user_id for the given Portal user.

    PlaybackSession.user_id stores the raw Emby UUID. We pick the most
    frequent value matching the user/profile filter (a single profile
    can in theory have multiple Emby accounts wired up over time, but
    the dominant one is the real owner of the library state)."""
    try:
        row = (await db.execute(
            select(
                PlaybackSession.user_id,
                func.count(PlaybackSession.id).label("c"),
            )
            .where(user_filter)
            .group_by(PlaybackSession.user_id)
            .order_by(func.count(PlaybackSession.id).desc())
            .limit(1)
        )).first()
        if row and row.user_id:
            return row.user_id
    except Exception:  # noqa: S110 -- intentional best-effort fallback, silently degrades to default behaviour
        pass
    return None


async def _bulk_fetch_emby_info(
    item_ids: list[str], emby_url: str, emby_key: str,
) -> dict[str, dict]:
    """Fetch `{emby_id: {has_image, tmdb_id}}` in a single Items call.
    Needed by the profile carousels so MediaCard clicks land on the
    right TMDB detail page (Emby IDs aren't routable by themselves)."""
    if not item_ids or not emby_url or not emby_key:
        return {}
    try:
        res = await get_internal_client().get(
            f"{emby_url}/Items",
            params={"Ids": ",".join(item_ids), "Fields": "ImageTags,ProviderIds"},
            headers={"X-Emby-Token": emby_key},
            timeout=10.0,
        )
        if res.status_code != 200:
            return {}
        out: dict[str, dict] = {}
        for item in res.json().get("Items", []):
            iid = item.get("Id")
            if iid not in item_ids:
                continue
            tags = item.get("ImageTags") or {}
            providers = item.get("ProviderIds") or {}
            tmdb_raw = providers.get("Tmdb") or providers.get("tmdb")
            try:
                tmdb_id = int(tmdb_raw) if tmdb_raw is not None else None
            except (TypeError, ValueError):
                tmdb_id = None
            out[iid] = {
                "has_image": bool(tags.get("Primary")),
                "tmdb_id": tmdb_id,
            }
        return out
    except Exception:
        return {}


# What a play says of its series: the id it had then, if it was kept, and its name.
type SeriesPlayed = tuple[str | None, str]


async def find_series(
    played: Collection[SeriesPlayed], emby_url: str, emby_key: str,
) -> dict[SeriesPlayed, str]:
    """The id each of these series has there today: the one its play bears while it is held, else
    the one of a series of that very name. Those it has no more are left out."""
    if not emby_url or not emby_key:
        return {}
    # A series that left the library bears an id of ours, « tmdb:1 », that means nothing there.
    borne = sorted({series_id for series_id, _ in played if series_id and ":" not in series_id})
    held = await _bulk_fetch_emby_info(borne, emby_url, emby_key)
    names = sorted({name for series_id, name in played if series_id not in held})
    named = dict(zip(
        names, await asyncio.gather(*(_series_named(name, emby_url, emby_key) for name in names)), strict=True,
    ))
    today = {one: one[0] if one[0] in held else named[one[1]] for one in played}
    return {one: series_id for one, series_id in today.items() if series_id}


async def _series_named(name: str, emby_url: str, emby_key: str) -> str | None:
    """The search also gives those whose name holds this one."""
    try:
        res = await get_internal_client().get(
            f"{emby_url}/Items",
            params={
                "SearchTerm": name,
                "IncludeItemTypes": "Series",
                "Recursive": "true",
                "Limit": str(_NAMESAKES),
            },
            headers={"X-Emby-Token": emby_key},
        )
        items = (res.json() or {}).get("Items", []) if res.status_code == 200 else []
    except Exception as exc:
        logger.debug("[PROFILE] series search error: %s", exc)
        return None
    return next((item["Id"] for item in items if item.get("Id") and _spelled(item.get("Name")) == _spelled(name)), None)


def _spelled(name: str | None) -> str | None:
    """Spelling aside, but for a name made of signs alone."""
    return plain(name) or name
