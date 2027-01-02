"""The same moment for several gestures: each in a session of its own, as requests are."""
import asyncio

from sqlalchemy.ext.asyncio import AsyncSession


async def at_once(db: AsyncSession, *calls) -> list:
    """What each of these calls answers, all started together. None may wait for the others without end.
    Fourteen at most: the pool has fifteen connections, and the test holds one."""
    ready = asyncio.Barrier(len(calls))

    async def alone(call):
        async with AsyncSession(db.bind, expire_on_commit=False) as session:
            await session.connection()  # the time it takes to open one would leave each gesture alone
            await ready.wait()
            return await call(session)

    async with asyncio.timeout(30):
        return await asyncio.gather(*map(alone, calls))
