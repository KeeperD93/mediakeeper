"""Which libraries the media server closes to each of its users.

Read every hour, before the libraries, and kept: a trophy check then knows what a player can open
without asking the media server. What it does not say is neither open nor closed.
"""
import json
import logging
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.http_client import get_internal_client
from services.emby.config import _get_emby_config
from services.emby.users import list_emby_users
from services.portal.gdpr_erased import is_erased, load_erased_identities
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.library_access")

LIBRARY_ACCESS_SETTING: Final[str] = "library.closed_to_users"
# Past that, nobody knows any more: a library can have been opened since, and a trophy is given for good.
# What was closed goes on keeping the names quiet.
_HOLDS_FOR = timedelta(hours=24)


@dataclass(frozen=True)
class LibraryAccess:
    # By id, the name each had when this was read: installed again, the media server gives an id to another.
    names: Mapping[str, str] = field(default_factory=dict)
    # By user of the media server, nothing for one who can open them all.
    closed: Mapping[str, Collection[str]] = field(default_factory=dict)
    # Whether it was read lately enough to say what is open or closed.
    holds: bool = True

    def is_closed(self, emby_user_id: str | None, library_id: str, name: str) -> bool:
        return self._is_the_one(library_id, name) and library_id in self.closed.get(emby_user_id or "", ())

    def is_open(self, emby_user_id: str | None, library_id: str, name: str) -> bool:
        closed = self.closed.get(emby_user_id or "")
        return self._is_the_one(library_id, name) and closed is not None and library_id not in closed

    def _is_the_one(self, library_id: str, name: str) -> bool:
        return self.holds and self.names.get(library_id) == name


async def load_library_access(db: AsyncSession) -> LibraryAccess:
    kept = json.loads(await get_setting(db, LIBRARY_ACCESS_SETTING) or "{}")
    if not kept:
        return LibraryAccess()
    age = abs(datetime.now(UTC) - datetime.fromisoformat(kept["read_at"]))
    return LibraryAccess(kept["names"], kept["closed"], holds=age <= _HOLDS_FOR)


async def read_library_access(db: AsyncSession) -> None:
    """What was known stays when the media server does not say it."""
    config = await _get_emby_config(db)
    if not config:
        return
    users = await list_emby_users(db)  # Without a connection of the pool from here on.
    libraries = await _ask_libraries(*config)
    if not users or not libraries:
        logger.warning("[LIBRARIES] who can open them is not known: %s users, %s libraries told", len(users), len(libraries))
        return
    erased = await load_erased_identities(db)
    closed = {
        user["Id"]: ids for user in users
        if user.get("Id") and not is_erased(erased, user["Id"], None)
        and (ids := _closed_to(user.get("Policy") or {}, libraries)) is not None
    }
    kept = {
        "read_at": datetime.now(UTC).isoformat(), "closed": closed,
        "names": {library["Id"]: library["Name"] for library in libraries},
    }
    await set_setting(db, LIBRARY_ACCESS_SETTING, json.dumps(kept, sort_keys=True))


async def _ask_libraries(url: str, api_key: str) -> list[dict]:
    try:
        answer = await get_internal_client().get(
            f"{url}/Library/SelectableMediaFolders", headers={"X-Emby-Token": api_key}, timeout=15.0,
        )
        libraries = answer.json() if answer.status_code == 200 else None
        problem = f"HTTP {answer.status_code}"
    except (httpx.RequestError, ValueError) as error:
        libraries, problem = None, type(error).__name__
    if not isinstance(libraries, list):
        logger.warning("[LIBRARIES] no answer about who can open them: %s", problem)
        return []
    return [one for one in libraries if one.get("Id") and one.get("Guid")]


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
