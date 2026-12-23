"""What the page of the libraries shows of a pass that is not over, or that brought nothing."""
import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from services.stats_aggregator.libraries import (
    get_libraries_stats,
    refresh_library_cache,
)
from tests._library_inventory_helpers import (
    START,
    MediaServer,
    answering,
    episode,
    film,
    library,
    pages,
    read,
)
from tests._postgres_database import needs_postgres


async def _shown(db, server: MediaServer) -> dict[str, tuple]:
    """The page, opened while ``server`` answers: titles and size of each library."""
    with answering(server) as clock:
        clock.now.return_value = START
        return {one["name"]: (one["total_items"], one["size_bytes"]) for one in await get_libraries_stats(db)}


async def _while_titles_are_awaited(db, server: MediaServer, visit) -> None:
    """Run ``visit`` in the middle of a pass: the counts of a library came, its first titles did not."""
    asked, visited, ask = asyncio.Event(), asyncio.Event(), server.get

    async def slow(url, params=None, **more):
        if params and pages(params) and not asked.is_set():
            asked.set()
            await visited.wait()
        return await ask(url, params=params, **more)

    async def alone():
        async with AsyncSession(db.bind, expire_on_commit=False) as session:
            await refresh_library_cache(session)

    with answering(server) as clock:
        clock.now.return_value = START
        server.get = slow
        async with asyncio.timeout(60):
            running = asyncio.create_task(alone())
            await asked.wait()
            async with AsyncSession(db.bind, expire_on_commit=False) as session:
                await visit(session)
            visited.set()
            await running


async def test_a_library_nothing_is_known_of_is_not_shown_as_empty(db_session):
    server = MediaServer(films=[film(1)], series=[episode(1)])
    server.refuses = lambda params: params["ParentId"] == "series"
    at = await read(db_session, server)
    assert await library(db_session, "series")

    assert await _shown(db_session, server) == {"films": (1, 10)}

    server.refuses = pages  # Its counts are something: the size is what is missing.
    await read(db_session, server, at)
    assert await _shown(db_session, server) == {"films": (1, 10), "series": (1, 0)}


async def test_the_page_reads_the_libraries_when_nothing_is_known_of_any(db_session):
    server = MediaServer(films=[film(1), film(2)])
    server.refuses = lambda params: True
    await read(db_session, server)
    assert await library(db_session, "films")

    server.refuses = lambda params: False
    assert await _shown(db_session, server) == {"films": (2, 20)}


@needs_postgres
async def test_the_page_opened_during_the_first_pass_shows_no_library_empty(db_session):
    server = MediaServer(films=[film(1), film(2)], series=[episode(1)])
    shown = []

    async def visit(db):
        shown.extend((one["name"], one["total_items"], one["size_bytes"]) for one in await get_libraries_stats(db))
    await _while_titles_are_awaited(db_session, server, visit)

    assert shown == [("films", 2, 20), ("series", 1, 10)]
