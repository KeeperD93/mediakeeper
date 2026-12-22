"""The fire-and-forget helper: nothing it starts is lost, and nothing it held stays."""
import asyncio

import pytest

from core import async_utils
from core.async_utils import safe_create_task


@pytest.mark.asyncio
async def test_a_task_is_held_until_it_ends_and_no_longer():
    gate = asyncio.Event()

    task = safe_create_task(gate.wait(), name="test.held")
    assert task in async_utils._running

    gate.set()
    await task
    await asyncio.sleep(0)
    assert task not in async_utils._running


@pytest.mark.asyncio
async def test_a_task_that_breaks_is_logged_and_let_go(caplog):
    async def broken() -> None:
        raise RuntimeError("synthetic failure")

    task = safe_create_task(broken(), name="test.broken")
    await asyncio.wait([task])
    await asyncio.sleep(0)

    assert "synthetic failure" in caplog.text
    assert task not in async_utils._running
