"""Where the media server says its libraries are."""
import logging

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.http_client import get_internal_client

from .config import _get_emby_config

logger = logging.getLogger("mediakeeper.emby")

# Files enough to tell a library, one whose folders are several included.
_TELL_IT = 200


async def get_library_folders(db: AsyncSession) -> tuple[list[str], list[str]]:
    """The folders of every library, then the paths of some of its films or episodes, as the media
    server names them; nothing at all when it does not say everything."""
    cfg = await _get_emby_config(db)
    if not cfg:
        return [], []
    url, api_key = cfg

    async def read(path: str, **params: str | int):
        answer = await get_internal_client().get(
            f"{url}{path}", params=params, headers={"X-Emby-Token": api_key}, timeout=15.0,
        )
        if answer.status_code != 200:
            raise ValueError(f"HTTP {answer.status_code}")
        return answer.json()

    folders: list[str] = []
    files: list[str] = []
    try:
        for library in await read("/Library/VirtualFolders"):
            folders += library.get("Locations") or []
            held = await read(
                "/Items", ParentId=library["ItemId"], Recursive="true", IncludeItemTypes="Movie,Episode",
                Fields="Path", Limit=_TELL_IT,
            )
            files += [item["Path"] for item in held.get("Items") or [] if item.get("Path")]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        logger.warning("[EMBY] libraries not read: %s", exc or type(exc).__name__)
        return [], []
    return folders, files
