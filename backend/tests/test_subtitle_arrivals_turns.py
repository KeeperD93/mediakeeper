"""The automatic download of subtitles: whose turn it is when a lot arrives, and the better copies."""
import json
from datetime import timedelta

import pytest

from services import subtitle_arrivals
from services.settings import get_setting
from tests._library_inventory_helpers import (
    SECOND,
    MediaServer,
    dealt_anew,
    episode,
    film,
)
from tests._subtitle_arrivals_bench import Automatic

DAY = timedelta(days=1)
FOUND = {"results": [{"file_id": 7, "quality_score": 4.0, "language": "fr"}]}
BETTER = 1360 * SECOND


@pytest.fixture
def server() -> MediaServer:
    return MediaServer(films=[film(1), film(2)], series=[episode(1), episode(2)])


@pytest.fixture
def automatic(db_session, monkeypatch, server) -> Automatic:
    return Automatic(db_session, monkeypatch, server)


async def _days(automatic, count: int, each_day=lambda day: None) -> list[str]:
    """What is looked for, a day after the other."""
    looks = []
    for day in range(count):
        each_day(day)
        await automatic.reads()
        while some := await automatic.passes():
            looks += some
        automatic.at += DAY
    return looks


def _a_quota(automatic, a_day: int) -> dict:
    """So many downloads a day: a film whose subtitle was downloaded misses none any more."""
    automatic.finds.return_value, quota = FOUND, {"left": a_day}

    async def give(*_args, **_kwargs):
        if not quota["left"]:
            return {"error": "quota_exhausted"}
        quota["left"] -= 1
        automatic.streams[automatic.asked[-1]] = [{"Type": "Subtitle", "Codec": "subrip", "Language": "fre"}]
        return {"success": True, "remaining": quota["left"]}

    automatic.gives.side_effect = give
    return quota


@pytest.mark.parametrize("age", [2, 8, 30])
async def test_a_better_copy_of_an_episode_is_looked_at_for_a_week_too(automatic, server, age):
    """Its name is another: the subtitle of the first one is lost. One title more arrives each day meanwhile."""
    await automatic.settled()
    server.titles["series"].append(episode(3))
    await _days(automatic, age, lambda day: server.titles["films"].append(film(100 + day)))

    server.titles["series"][-1] = episode(3, Id="better", RunTimeTicks=BETTER)
    looks = await _days(automatic, 12, lambda day: server.titles["films"].append(film(200 + day)))

    assert looks.count("Test Series s1 3") == 8


async def test_a_copy_of_an_episode_added_beside_the_first_one_is_looked_at(automatic, server):
    await automatic.settled()
    server.titles["series"].append(episode(1, Id="4k", RunTimeTicks=BETTER))

    assert await _days(automatic, 3) == ["Test Series s1 1"] * 3


@pytest.mark.parametrize("opened", ["at once", "later"])
async def test_the_same_episodes_under_other_ids_are_no_better_copies(automatic, server, opened):
    """The media server was installed again. One of the episodes is there twice."""
    server.titles["series"].append(episode(1, Id="4k", RunTimeTicks=BETTER))
    await automatic.settled()
    again = dealt_anew(*server.titles["series"])
    server.titles["series"] = again if opened == "at once" else [{**item, "RunTimeTicks": None} for item in again]
    looks = await _days(automatic, 1)
    server.titles["series"] = again

    # Those that are not opened yet are not known: tomorrow.
    assert looks + await _days(automatic, 10) == []


@pytest.mark.parametrize("other", [{"season": 2}, {"number": 9}, {"series": "s2"}])
async def test_only_the_same_episode_says_that_a_copy_is_no_better(automatic, server, other):
    """Another one that lasts as long, to the tick, does not."""
    server.titles["series"].append(episode(**({"number": 1} | other), RunTimeTicks=BETTER))
    await automatic.settled()

    server.titles["series"][0] = episode(1, Id="better", RunTimeTicks=BETTER)

    assert await _days(automatic, 1) == ["Test Series s1 1"]


async def test_a_copy_that_may_be_the_one_never_opened_is_no_better(automatic, server):
    server.titles["series"].append(episode(1, Id="4k", RunTimeTicks=None))
    await automatic.settled()

    server.titles["series"][-1] = episode(1, Id="again", RunTimeTicks=BETTER)

    assert await _days(automatic, 2) == []


async def test_a_new_library_of_better_copies_brings_no_arrival(automatic, server):
    """As any other: what its first readings bring was there before."""
    await automatic.settled()
    server.titles["series 4k"], server.types["series 4k"] = [], "tvshows"
    for number in (1, 2):
        server.titles["series 4k"].append(episode(number, Id=f"4k-{number}", RunTimeTicks=BETTER + number))
        await automatic.reads()

    assert await _days(automatic, 3) == []


async def test_films_listed_again_before_they_are_opened_are_no_arrival(automatic, server):
    await automatic.settled()
    again = dealt_anew(*server.titles["films"])
    server.titles["films"] = [{**item, "RunTimeTicks": None} for item in again]
    automatic.streams = {item["Name"]: [] for item in again}
    looks = []
    for _ in range(3):
        await automatic.reads()
        looks += await automatic.passes()
        server.titles["films"] = again
        automatic.streams.clear()

    assert looks + await _days(automatic, 3) == []


async def test_a_better_copy_that_is_opened_later_is_looked_at_then(automatic, server):
    await automatic.settled()
    server.titles["series"][0] = episode(1, Id="better", RunTimeTicks=None)
    assert await _days(automatic, 1) == []

    server.titles["series"][0] = episode(1, Id="better", RunTimeTicks=BETTER)

    assert await _days(automatic, 2) == ["Test Series s1 1"] * 2


@pytest.mark.parametrize("lot", ["films", "series"])
async def test_a_library_where_a_lot_arrives_does_not_hold_the_others_back(automatic, server, monkeypatch, lot):
    monkeypatch.setattr(subtitle_arrivals, "AT_ONCE", 3)
    await automatic.settled()
    make, other, one = (film, "series", episode(3)) if lot == "films" else (episode, "films", film(3))
    server.titles[lot] += [make(number) for number in range(10, 30)]
    server.titles[other].append(one)
    await automatic.reads()

    looks = await automatic.passes()

    assert len(looks) == 3
    assert ("Test Series s1 3" if other == "series" else "Test Movie 3") in looks


async def test_the_latest_goes_before_a_lot_that_arrived_and_nobody_is_forgotten(automatic, server, monkeypatch):
    monkeypatch.setattr(subtitle_arrivals, "AT_ONCE", 3)
    await automatic.settled()
    server.titles["films"] += [film(number) for number in range(10, 30)]
    await automatic.reads()
    looks = await automatic.passes()
    assert looks == ["Test Movie 10", "Test Movie 11", "Test Movie 12"]

    server.titles["films"].append(film(30))
    await automatic.reads()
    looks += await automatic.passes()
    assert looks[3:] == ["Test Movie 30", "Test Movie 13", "Test Movie 14"]
    while some := await automatic.passes():
        looks += some

    assert sorted(looks) == [f"Test Movie {number}" for number in range(10, 31)]


async def test_a_lot_that_takes_weeks_of_quota_is_gone_through(automatic, server):
    """Two downloads a day, one for the film of the day: the others wait their turn, more than a week."""
    quota = _a_quota(automatic, 2)
    await automatic.settled()
    server.titles["films"] += [film(number) for number in range(10, 25)]

    waited = []
    for day in range(16):
        quota["left"] = 2
        await automatic.reads()
        await automatic.passes()
        waited += [title for title in (f"Test Movie {99 + day}",) if day and title not in automatic.streams]
        server.titles["films"].append(film(100 + day))
        automatic.at += DAY

    assert waited == []
    assert {f"Test Movie {number}" for number in range(10, 25)} <= set(automatic.streams)


async def test_the_library_looked_at_last_lets_the_others_go_first(automatic, server):
    quota = _a_quota(automatic, 1)
    await automatic.settled()

    given = []
    for day in range(6):
        quota["left"] = 1
        server.titles["films"].append(film(100 + day))
        server.titles["series"].append(episode(100 + day))
        await automatic.reads()
        given += [title.split()[1] for title in await automatic.passes()]
        automatic.at += DAY

    assert given in (["Movie", "Series"] * 3, ["Series", "Movie"] * 3)


async def test_only_the_titles_of_the_week_are_remembered(automatic, server, db_session):
    await automatic.settled()

    await _days(automatic, 40, lambda day: server.titles["films"].append(film(100 + day)))

    kept = json.loads(await get_setting(db_session, "subtitle_auto.last_check"))
    assert max(len(looked) for _, looked in kept["libraries"].values()) <= 9
    assert len(kept["lines"]) <= 10


async def test_episodes_numbered_otherwise_are_no_better_copies(automatic, server):
    """Put in another order in the media server, each takes the place of the next one."""
    server.titles["series"] += [episode(number) for number in range(3, 7)]
    await automatic.settled()
    server.titles["series"] = [{**item, "IndexNumber": item["IndexNumber"] + 1} for item in server.titles["series"]]

    # Nobody ever held the place of the last one.
    assert set(await _days(automatic, 2)) == {"Test Series s1 7"}
