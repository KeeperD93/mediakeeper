"""Whether a library still grows: whoever has watched all it holds so far has not watched all of it."""
from datetime import timedelta

import pytest

from services.stats_aggregator.libraries import _listing
from tests._library_inventory_helpers import (
    HOUR,
    MediaServer,
    episode,
    film,
    library,
    read,
    titles,
)


async def _quiet(db, library_id: str = "films") -> int:
    return (await library(db, library_id)).quiet_readings


async def test_the_readings_that_bring_nothing_are_counted_until_one_brings_a_title(db_session):
    server = MediaServer(films=[film(1), film(2)])
    at = await read(db_session, server)
    assert await _quiet(db_session) == 0

    at = await read(db_session, server, at, times=3)
    assert await _quiet(db_session) == 3
    server.titles["films"].pop()  # One that leaves brings nothing.
    at = await read(db_session, server, at)
    assert await _quiet(db_session) == 4

    server.titles["films"].append(film(3))
    at = await read(db_session, server, at)
    assert await _quiet(db_session) == 0
    await read(db_session, server, at)
    assert await _quiet(db_session) == 1


@pytest.mark.parametrize("moved", ["to a library already there", "as a second copy", "as one better copy each"])
async def test_episodes_known_elsewhere_make_a_library_grow(db_session, moved):
    """They keep the day they came, which says nothing of the library they reach."""
    known = [episode(number) for number in range(1, 7)]
    server = MediaServer(series=list(known), shows=[episode(1, series="s2")])
    at = await read(db_session, server, times=5)
    arrived = {title.arrived_at for title in await titles(db_session, series_id="s1")}
    into = "series" if moved == "as one better copy each" else "shows"
    others = [] if into == "series" else server.titles["shows"]
    again = [{**item, "Id": f"new {item['Id']}"} for item in known]

    for hour in range(1, 4):
        if moved != "as a second copy":
            server.titles["series"] = known[2 * hour:]
        server.titles[into] = [*others, *again[:2 * hour], *(known[2 * hour:] if into == "series" else [])]
        at = await read(db_session, server, at)
        assert await _quiet(db_session, into) == 0

    assert {title.arrived_at for title in await titles(db_session, series_id="s1")} == arrived
    await read(db_session, server, at)
    assert await _quiet(db_session, into) == 1


async def test_a_reading_that_does_not_count_can_still_bring_a_title(db_session, monkeypatch):
    monkeypatch.setattr(_listing, "_PAGE_SIZE", 2)
    server = MediaServer(films=[film(n) for n in range(4)])
    at = await read(db_session, server, times=4)

    # Too close to the one before.
    await read(db_session, server, at - HOUR + timedelta(minutes=5))
    assert await _quiet(db_session) == 3
    server.titles["films"].insert(0, film(4))
    await read(db_session, server, at - HOUR + timedelta(minutes=10))
    assert await _quiet(db_session) == 0

    # Cut short.
    at = await read(db_session, server, at, times=2)
    server.refuses = lambda params: params.get("StartIndex") == 2
    at = await read(db_session, server, at)
    assert await _quiet(db_session) == 2
    server.titles["films"].insert(0, film(5))
    await read(db_session, server, at)
    assert await _quiet(db_session) == 0
