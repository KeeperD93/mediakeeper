"""The loop the tests run on hears the other threads, even after it lost the read that wakes it up."""
import asyncio
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Only the Windows loop loses it.")


async def test_the_tests_run_on_the_loop_that_hears():
    from tests._windows_loop import HearingLoop
    assert isinstance(asyncio.get_running_loop(), HearingLoop)


async def test_a_thread_is_heard_at_once_after_the_read_was_lost():
    loop = asyncio.get_running_loop()
    await asyncio.sleep(0)  # the read starts after the first step of the test
    loop._self_reading_future.set_exception(ConnectionResetError(22, "The I/O operation has been aborted"))
    await asyncio.sleep(0)

    started = time.perf_counter()
    async with asyncio.timeout(5):
        await loop.run_in_executor(None, time.sleep, 0.05)

    assert time.perf_counter() - started < 2
