"""What does not depend on who is asked about, read once however many players are loaded."""
from collections.abc import Awaitable, Callable, Hashable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession


class Shared:
    """Hand the same one to ``load_player`` for each of them, within one transaction that sees nothing
    change: what was read for the first is not read again for the last."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self._known: dict[Hashable, Any] = {}

    async def once[T](self, read: Callable[..., Awaitable[T]], *args: Hashable) -> T:
        """What ``read(db, *args)`` answers."""
        key = (read, *args)
        if key not in self._known:
            self._known[key] = await read(self.db, *args)
        return self._known[key]
