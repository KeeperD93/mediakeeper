"""An event loop that never goes deaf to the other threads, for the tests run on Windows.

There, a loop stopped and started again (a fixture, then the test, then the next fixture) loses once
in a while the read that wakes it up: Python says « Error on reading from the event loop self pipe »
and never reads again. Whatever a thread answers, the SQLite connection first, then waits for a timer:
the test looks frozen, or its database « did not close ». The read is simply started again here.
"""
import asyncio
from collections.abc import Callable, Mapping


class HearingLoop(asyncio.ProactorEventLoop):
    def _loop_self_reading(self, read: asyncio.Future | None = None) -> None:
        if (
            read is not None and read is self._self_reading_future
            and not read.cancelled() and isinstance(read.exception(), ConnectionResetError)
        ):
            read = self._self_reading_future = None
        super()._loop_self_reading(read)


def pytest_asyncio_loop_factories(config, item) -> Mapping[str, Callable[[], asyncio.AbstractEventLoop]]:
    return {"hearing": HearingLoop}
