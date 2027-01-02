"""Proxy images Emby/Jellyfin (posters + avatars) with cache LRU."""
import re
import logging
from collections import OrderedDict

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from core.http_client import get_internal_client
from core.log_text import one_line
from core.relayed_media import relayed_picture

from ._cache import _CACHE_MISS, _get_cached_blob, _store_cached_blob
from .config import _get_emby_config

logger = logging.getLogger("mediakeeper.emby")

_IMAGE_HIT_TTL = 900
_IMAGE_MISS_TTL = 60
_USER_IMAGE_HIT_TTL = 1800
_USER_IMAGE_MISS_TTL = 120
_IMAGE_CACHE_MAX = 256
_USER_IMAGE_CACHE_MAX = 256
# In pixels: enough for a card or a line, then for a picture that fills a scene of the year in review.
_POSTER_HEIGHT, _LARGE_POSTER_HEIGHT = 300, 900
_PHOTO_HEIGHT, _LARGE_PHOTO_HEIGHT = 80, 400

_image_cache: "OrderedDict[str, tuple[float, tuple[bytes, str] | None]]" = OrderedDict()
_user_image_cache: "OrderedDict[str, tuple[float, tuple[bytes, str] | None]]" = OrderedDict()


def _reset_image_caches() -> None:
    _image_cache.clear()
    _user_image_cache.clear()


def _picture(answer: httpx.Response, item_id: str) -> tuple[bytes, str] | None:
    """What Emby gave, None when it gave nothing or something else than a picture."""
    if answer.status_code != 200:
        return None
    announced = answer.headers.get("content-type")
    picture = relayed_picture(answer.content, announced)
    if picture is None:
        logger.warning("[EMBY] not a picture, left out: id=%s announced as %s", item_id, one_line(announced or "nothing"))
    return picture


async def proxy_image(
    db: AsyncSession, item_id: str, image_type: str = "Primary", *, large: bool = False,
) -> tuple[bytes, str] | None:
    """
    Download an Emby/Jellyfin image on the server side.
    image_type: Primary, Backdrop, Banner, Thumb...
    Return (bytes, content_type) ou None.
    """
    cfg = await _get_emby_config(db)
    await release_connection(db)  # Emby is slow, and so may be whoever receives the picture
    if not cfg or not item_id:
        return None

    # Validate item_id: alphanumeric only (anti-SSRF)
    if not re.match(r'^[a-zA-Z0-9]+$', item_id):
        return None

    allowed_types = {"Primary", "Backdrop", "Banner", "Thumb", "Art", "Logo"}
    if image_type not in allowed_types:
        image_type = "Primary"

    cache_key = f"{item_id}:{image_type}:{large}"
    cached = _get_cached_blob(_image_cache, cache_key)
    if cached is not _CACHE_MISS:
        return cached

    url, api_key = cfg
    headers = {"X-Emby-Token": api_key}

    max_h = (_LARGE_POSTER_HEIGHT if large else _POSTER_HEIGHT) if image_type == "Primary" else 500

    try:
        client = get_internal_client()
        res = await client.get(
            f"{url}/Items/{item_id}/Images/{image_type}",
            params={"maxHeight": max_h},
            headers=headers,
        )
        if picture := _picture(res, item_id):
            return _store_cached_blob(
                _image_cache,
                cache_key,
                picture,
                ttl=_IMAGE_HIT_TTL,
                max_entries=_IMAGE_CACHE_MAX,
            )
        # Fallback to Primary if Backdrop not available
        if image_type != "Primary":
            res = await client.get(
                f"{url}/Items/{item_id}/Images/Primary",
                params={"maxHeight": max_h},
                headers=headers,
            )
            if picture := _picture(res, item_id):
                return _store_cached_blob(
                    _image_cache,
                    cache_key,
                    picture,
                    ttl=_IMAGE_HIT_TTL,
                    max_entries=_IMAGE_CACHE_MAX,
                )
        if res.status_code not in (200, 404):
            logger.warning(
                "[EMBY] proxy_image HTTP %s pour item_id=%s type=%s",
                res.status_code,
                item_id,
                image_type,
            )
        return _store_cached_blob(
            _image_cache,
            cache_key,
            None,
            ttl=_IMAGE_MISS_TTL,
            max_entries=_IMAGE_CACHE_MAX,
        )
    except Exception as e:
        logger.error("Error proxy_image: %s", e)
        return None


async def proxy_user_image(db: AsyncSession, user_id: str, *, large: bool = False) -> tuple[bytes, str] | None:
    """Download l'image de profil d'un user Emby/Jellyfin."""
    cfg = await _get_emby_config(db)
    await release_connection(db)
    if not cfg or not user_id:
        return None

    if not re.match(r'^[a-zA-Z0-9]+$', user_id):
        return None

    cache_key = f"{user_id}:{large}"
    cached = _get_cached_blob(_user_image_cache, cache_key)
    if cached is not _CACHE_MISS:
        return cached

    url, api_key = cfg
    headers = {"X-Emby-Token": api_key}

    try:
        client = get_internal_client()
        res = await client.get(
            f"{url}/Users/{user_id}/Images/Primary",
            params={"maxHeight": _LARGE_PHOTO_HEIGHT if large else _PHOTO_HEIGHT},
            headers=headers,
        )
        if picture := _picture(res, user_id):
            return _store_cached_blob(
                _user_image_cache,
                cache_key,
                picture,
                ttl=_USER_IMAGE_HIT_TTL,
                max_entries=_USER_IMAGE_CACHE_MAX,
            )
        if res.status_code not in (200, 404):
            logger.warning(
                "[EMBY] proxy_user_image HTTP %s pour user_id=%s",
                res.status_code,
                user_id,
            )
        return _store_cached_blob(
            _user_image_cache,
            cache_key,
            None,
            ttl=_USER_IMAGE_MISS_TTL,
            max_entries=_USER_IMAGE_CACHE_MAX,
        )
    except Exception as e:
        logger.error("Error proxy_user_image: %s", e)
        return None
