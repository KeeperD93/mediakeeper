"""Closing the database of a test, without ever waiting for it for good.

Once in a while it never closed, on Windows: the loop no longer heard the thread of the connection
(``_windows_loop.py`` cures it), and the run stayed there with nothing to say which test it was.
Whatever else may hold it is now an error, that bears the name of the test.
"""
import asyncio
from collections.abc import Awaitable
from typing import Final

import pytest

# A loaded machine takes a few of them.
CLOSING_SECONDS: Final[float] = 60.0


async def close_in_time(closing: Awaitable[None], within: float = CLOSING_SECONDS) -> None:
    try:
        async with asyncio.timeout(within):
            await closing
    except TimeoutError:
        pytest.fail(f"The database of this test did not close within {within:g} s.", pytrace=False)
