"""Where the media server says its libraries are."""
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from core.http_client import get_internal_client

from .config import _get_emby_config

logger = logging.getLogger("mediakeeper.emby")


async def get_library_folders(db: AsyncSession) -> list[str]:
    """The folders of every library, as the media server names them; none when it does not say."""
    cfg = await _get_emby_config(db)
    if not cfg:
        return []
    url, api_key = cfg
    try:
        res = await get_internal_client().get(
            f"{url}/Library/VirtualFolders", headers={"X-Emby-Token": api_key}, timeout=15.0,
        )
        if res.status_code != 200:
            logger.warning("[EMBY] library folders not read: HTTP %s", res.status_code)
            return []
        return [folder for library in res.json() for folder in library.get("Locations") or []]
    except Exception:
        logger.exception("[EMBY] get_library_folders failed")
        return []
