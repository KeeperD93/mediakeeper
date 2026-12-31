"""Which libraries the media server closes to each of its users.

Read every hour, after the libraries, and kept: a trophy check then knows what a player can open
without asking the media server. What it does not say is neither open nor closed.
"""
import json
import logging
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Final

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.http_client import get_internal_client
from services.emby.config import _get_emby_config
from services.emby.users import list_emby_users
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.library_access")

LIBRARY_ACCESS_SETTING: Final[str] = "library.closed_to_users"


@dataclass(frozen=True)
class LibraryAccess:
    # By id, the name each had when this was read: installed again, the media server gives an id to another.
    names: Mapping[str, str] = field(default_factory=dict)
    # By user of the media server, nothing for one who can open them all.
    closed: Mapping[str, Collection[str]] = field(default_factory=dict)

    def is_closed(self, emby_user_id: str | None, library_id: str, name: str) -> bool:
        return self._is_the_one(library_id, name) and library_id in self.closed.get(emby_user_id or "", ())

    def is_open(self, emby_user_id: str | None, library_id: str, name: str) -> bool:
        closed = self.closed.get(emby_user_id or "")
        return self._is_the_one(library_id, name) and closed is not None and library_id not in closed

    def _is_the_one(self, library_id: str, name: str) -> bool:
        return self.names.get(library_id) == name


async def load_library_access(db: AsyncSession) -> LibraryAccess:
    kept = await get_setting(db, LIBRARY_ACCESS_SETTING)
    return LibraryAccess(**json.loads(kept)) if kept else LibraryAccess()


async def read_library_access(db: AsyncSession) -> None:
    """What was known stays when the media server does not say it."""
    config = await _get_emby_config(db)
    if not config:
        return
    users = await list_emby_users(db)  # Without a connection of the pool from here on.
    libraries = await _ask_libraries(*config)
    if not users or not libraries:
        logger.warning("[LIBRARIES] the media server did not say who can open them")
        return
    closed = {
        user["Id"]: ids for user in users
        if user.get("Id") and (ids := _closed_to(user.get("Policy") or {}, libraries)) is not None
    }
    names = {library["Id"]: library["Name"] for library in libraries}
    await set_setting(db, LIBRARY_ACCESS_SETTING, json.dumps({"names": names, "closed": closed}, sort_keys=True))


async def _ask_libraries(url: str, api_key: str) -> list[dict]:
    try:
        answer = await get_internal_client().get(
            f"{url}/Library/SelectableMediaFolders", headers={"X-Emby-Token": api_key}, timeout=15.0,
        )
        libraries = answer.json() if answer.status_code == 200 else None
    except (httpx.RequestError, ValueError):
        return []
    return [one for one in libraries if one.get("Id") and one.get("Guid")] if isinstance(libraries, list) else []


def _closed_to(policy: Mapping, libraries: Iterable[Mapping]) -> list[str] | None:
    """``None`` when the settings of the user say nothing."""
    if policy.get("EnableAllFolders") is True:
        return []
    enabled = policy.get("EnabledFolders")
    if not isinstance(enabled, list):
        return None
    excluded = set(policy.get("ExcludedSubFolders") or ())

    def is_closed(library: Mapping) -> bool:
        folders = {f"{library['Guid']}_{folder.get('Id')}" for folder in library.get("SubFolders") or ()}
        return library["Guid"] not in enabled or (bool(folders) and folders <= excluded)

    return [library["Id"] for library in libraries if is_closed(library)]
