"""The disks of the places of the media. One that is away leaves an empty folder in its stead, which looks like a folder
to fill: what goes there is hidden once the disk is back."""
import json
import logging
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from functools import cache
from pathlib import Path
from typing import Final

from sqlalchemy.exc import SQLAlchemyError

from constants.db_locks import LOCK_PLACE_NUMBERS
from core import database
from core.database import lock_until_commit
from services.media_manager._io import _REBUILT_BY_THE_SYSTEM
from services.media_manager._paths import _media_roots
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.file_gestures")

PLACES_SETTING: Final[str] = "media_manager.place_numbers"


def is_empty(folder: Path) -> bool:
    """Whether nothing is in it but what the system writes by itself."""
    with os.scandir(folder) as inside:
        return all(one.name in _REBUILT_BY_THE_SYSTEM for one in inside)


def has_left(place: Path, number: int) -> bool:
    """Whether the disk of a place went since it had this number. Some shares give a folder another one now and then: one
    that holds something is there."""
    now = number_of(place)
    try:
        return now is None or now != number and is_empty(place)
    except OSError:
        return True


def number_of(folder: Path) -> int | None:
    try:
        return folder.stat().st_ino
    except OSError:
        return None


class Places:
    """The number of the folder of each place when something was in it: under another one, and empty, it is not it."""

    def __init__(self, known: Mapping[str, int]):
        self.numbers = dict(known)
        self._roots = _media_roots()
        # Each look asks the disk: once for all the files that go there.
        self._is_away = cache(self._look)
        self._number_of = cache(number_of)

    def is_away(self, folder: Path) -> bool:
        """Whether the disk of the place this folder is in is away, as far as can be told."""
        return any(self._is_away(root) for root in self._roots if root == folder or root in folder.parents)

    def mark_of(self, folder: Path) -> tuple[Path, int] | None:
        """The place this folder is in, and its number: another one later, and its disk went meanwhile."""
        around = [root for root in self._roots if root == folder or root in folder.parents]
        root = max(around, key=lambda one: len(one.parts), default=None)
        number = self._number_of(root) if root else None
        return (root, number) if root and number is not None else None

    def _look(self, root: Path) -> bool:
        try:
            number = root.stat().st_ino
            holds_nothing = is_empty(root)
        except FileNotFoundError:
            # Of several places on one disk, none is left: they would be made again in its stead.
            return str(root) in self.numbers
        except OSError:
            # Whatever goes there says why it could not.
            return False
        if holds_nothing:
            return self.numbers.get(str(root), number) != number
        self.numbers[str(root)] = number
        return False


@asynccontextmanager
async def known_places() -> AsyncIterator[Places]:
    """The places as they were last seen. What a look at them changes is kept for the next time."""
    async with database.AsyncSessionLocal() as db:
        known = _read(await get_setting(db, PLACES_SETTING))
    places = Places(known)
    yield places
    changed = {path: number for path, number in places.numbers.items() if known.get(path) != number}
    if not changed:
        return
    try:
        async with database.AsyncSessionLocal() as db:
            # Several gestures can end at once: each adds its own to those of the others.
            await lock_until_commit(db, LOCK_PLACE_NUMBERS)
            kept = _read(await get_setting(db, PLACES_SETTING))
            await set_setting(db, PLACES_SETTING, json.dumps(kept | changed))
    except SQLAlchemyError:
        # The next gesture notes them: none is stopped for that.
        logger.warning("[FILES] The numbers of the places could not be noted", exc_info=True)


def _read(kept: str | None) -> dict[str, int]:
    try:
        return {str(path): int(number) for path, number in json.loads(kept or "{}").items()}
    except (ValueError, TypeError, AttributeError):
        logger.warning("[FILES] The numbers of the places could not be read: they are noted again")
        return {}
