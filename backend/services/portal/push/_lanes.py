"""How many sends run side by side: a bound for the instance, a tighter one for
each account, so that no account's devices can take every place at once."""
import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from weakref import WeakValueDictionary

from constants.push import SENDS_AT_ONCE, SENDS_AT_ONCE_PER_ACCOUNT

# Kept only while somebody holds or awaits a place, hence nothing to clean up.
# The loop is part of the key, a semaphore belonging to the one it waited on.
_places: WeakValueDictionary[
    tuple[asyncio.AbstractEventLoop, int | None], asyncio.Semaphore
] = WeakValueDictionary()


def _places_of(user_id: int | None) -> asyncio.Semaphore:
    """The places of one account, or of the whole instance for ``None``."""
    limit = SENDS_AT_ONCE if user_id is None else SENDS_AT_ONCE_PER_ACCOUNT
    return _places.setdefault((asyncio.get_running_loop(), user_id), asyncio.Semaphore(limit))


@asynccontextmanager
async def place_for(user_id: int) -> AsyncIterator[None]:
    """Wait for a place to send to this account, and give it back after.

    Its own first: an account waiting behind itself takes nothing from anybody.
    """
    async with _places_of(user_id), _places_of(None):
        yield
