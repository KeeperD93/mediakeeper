"""Several passes over the libraries at once: a page opened on an empty cache starts one of its own."""
import asyncio
import random

from sqlalchemy.ext.asyncio import AsyncSession

from services.stats_aggregator.libraries import (
    _inventory,
    _listing,
    _refresh,
    refresh_library_cache,
)
from tests._library_inventory_helpers import (
    HOUR,
    START,
    MediaServer,
    answering,
    episode,
    film,
    library,
    read,
    titles,
)
from tests._postgres_database import needs_postgres

pytestmark = needs_postgres


async def _three_at_once(db, server: MediaServer, at) -> None:
    async def alone():
        async with AsyncSession(db.bind, expire_on_commit=False) as session:
            await refresh_library_cache(session)

    with answering(server) as clock:
        clock.now.return_value = at
        async with asyncio.timeout(60):
            await asyncio.gather(alone(), alone(), alone())


async def test_passes_at_the_same_time_count_as_one(db_session, caplog):
    server = MediaServer(films=[film(n) for n in range(50)], series=[episode(n) for n in range(1, 50)])
    await _three_at_once(db_session, server, START)
    assert len(await titles(db_session)) == 99
    assert [(await library(db_session, one)).complete_readings for one in server.titles] == [1, 1]

    server.titles["films"] = server.titles["films"][:20]
    await _three_at_once(db_session, server, START + HOUR)

    assert {title.missed_readings for title in await titles(db_session, library_id="films")} == {0, 1}
    assert [(await library(db_session, one)).complete_readings for one in server.titles] == [2, 2]
    assert "not refreshed" not in caplog.text


async def test_libraries_named_in_another_order_block_nobody(db_session):
    """Each pass writes them all down in one go: in the order of the answer, two would wait for each other."""
    libraries = {str(number): {"Name": f"Library {number}"} for number in range(300)}
    await _refresh._keep_libraries(db_session, libraries)

    async def alone(answered: dict):
        async with AsyncSession(db_session.bind) as session:
            await _refresh._keep_libraries(session, answered)
    async with asyncio.timeout(60):
        for _ in range(3):
            await asyncio.gather(alone(libraries), alone(dict(reversed(libraries.items()))))


async def test_passes_that_cross_while_everything_moves_leave_no_trace(db_session, monkeypatch, caplog):
    monkeypatch.setattr(_listing, "_PAGE_SIZE", 40)
    monkeypatch.setattr(_inventory, "_AT_ONCE", 25)
    dice = random.Random(7)
    server = MediaServer(series=[episode(n, season=1 + n // 20, Id=str(n)) for n in range(200)])

    def move():
        held = server.titles["series"]
        for _ in range(5):
            held.pop(dice.randrange(len(held)))
        # Some come back, some are new, and some take an id another had.
        taken = {item["Id"] for item in held}
        for number in {dice.randrange(260) for _ in range(5)}:
            if str(number) not in taken:
                held.insert(dice.randrange(len(held)), episode(number, season=dice.randrange(1, 12), Id=str(number)))

    at = START
    for _ in range(12):
        server.between_pages = move
        await _three_at_once(db_session, server, at)
        server.between_pages = lambda: None
        at = await read(db_session, server, at + HOUR)

        there = {title.item_id: (title.season_number, title.episode_number) for title in await titles(db_session, missed_readings=0) if title.item_id}
        assert there == {item["Id"]: (item["ParentIndexNumber"], item["IndexNumber"]) for item in server.titles["series"]}
    assert "not refreshed" not in caplog.text
