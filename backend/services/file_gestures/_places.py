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

from core import database
from services.media_manager._paths import _media_roots
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.file_gestures")

PLACES_SETTING: Final[str] = "media_manager.place_numbers"


class Places:
    """The number of the folder of each place when something was in it: under another one, and empty, it is not it."""

    def __init__(self, known: Mapping[str, int]):
        self.numbers = dict(known)
        self._roots = _media_roots()
        # Each look asks the disk: once for all the files that go there.
        self._is_away = cache(self._look)

    def is_away(self, folder: Path) -> bool:
        """Whether the disk of the place this folder is in is away, as far as can be told."""
        return any(self._is_away(root) for root in self._roots if root == folder or root in folder.parents)

    def _look(self, root: Path) -> bool:
        try:
            number = root.stat().st_ino
            with os.scandir(root) as inside:
                is_empty = next(inside, None) is None
        except OSError:
            # Whatever goes there says why it could not.
            return False
        if is_empty:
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
    if places.numbers != known:
        async with database.AsyncSessionLocal() as db:
            await set_setting(db, PLACES_SETTING, json.dumps(places.numbers))


def _read(kept: str | None) -> dict[str, int]:
    try:
        return {str(path): int(number) for path, number in json.loads(kept or "{}").items()}
    except (ValueError, TypeError, AttributeError):
        logger.warning("[FILES] The numbers of the places could not be read: they are noted again")
        return {}
