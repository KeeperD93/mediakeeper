"""A test whose database never closes is an error, not a run that never ends."""
import asyncio

import pytest

from tests._closing import close_in_time


async def test_what_never_closes_is_an_error():
    with pytest.raises(pytest.fail.Exception, match="did not close within 0.01 s"):
        await close_in_time(asyncio.Event().wait(), within=0.01)


async def test_what_closes_is_waited_for():
    closed = []

    async def close():
        await asyncio.sleep(0)
        closed.append(True)

    await close_in_time(close())
    assert closed


async def test_the_reason_it_did_not_close_is_told():
    async def close():
        raise RuntimeError("refused")

    with pytest.raises(RuntimeError, match="refused"):
        await close_in_time(close())
