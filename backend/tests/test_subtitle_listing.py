"""The titles that lack a language, or hold a track, in a large library: how many there really are, and each of them."""
import asyncio
from types import SimpleNamespace

import httpx
import pytest

from core import http_client
from services.opensubtitles import _listing
from tests._answering_services import EMBY, services, shelf  # noqa: F401 -- fixture

ITEMS = "/Items"
LIBRARY, STREAMS = "/api/subtitles/library", "/api/subtitles/search-streams"


@pytest.fixture
def clock(monkeypatch):
    clock = SimpleNamespace(now=1000.0, monotonic=lambda: clock.now)
    monkeypatch.setattr(_listing, "time", clock)
    return clock


def _film(number: int, *languages: str) -> dict:
    return {
        "Id": f"f{number}", "Type": "Movie", "Name": f"Test Movie {number:05}", "ParentId": "films",
        "MediaSources": [{"Path": f"/media/{number}.mkv", "Size": number, "MediaStreams": [
            {"Type": "Subtitle", "Codec": "subrip", "Language": language} for language in languages
        ]}],
    }


async def _open(client, page: str = LIBRARY, **asked) -> dict:
    asked = ({"query": "eng"} if page == STREAMS else {"languages": "fre", "status": "missing"}) | asked
    answer = await client.get(page, params=asked)
    assert answer.status_code == 200
    return answer.json()


def _numbers(page: dict) -> list[int]:
    return [int(item["item_id"][1:]) for item in page["items"]]


def _library(size: int, lacking: set[int]) -> list[dict]:
    """Those that lack French are also those with an English track."""
    return [_film(number, "eng" if number in lacking else "fre") for number in range(size)]


@pytest.mark.parametrize("page", [LIBRARY, STREAMS])
@pytest.mark.parametrize(("size", "lacking"), [
    (2000, set(range(60))), (201, {*range(50), 200}), (450, {5, 199, 200, 399, 400, 449}), (450, set(range(450))),
], ids=["all at the head", "one at the very end", "on the edge of the readings", "every one"])
async def test_the_pages_hold_every_title_and_say_how_many(services, authed_client, page, size, lacking):
    services.gives[ITEMS] = shelf(_library(size, lacking))
    limit, found = 50, []
    for start in range(0, len(lacking) + limit, limit):
        answer = await _open(authed_client, page, start=start, limit=limit)
        assert answer["total"] == len(lacking)
        assert (answer["counting"], answer["partial"]) == (False, False)
        found += _numbers(answer)
    assert found == sorted(lacking)


async def test_the_library_is_read_once_for_all_the_pages(services, authed_client):
    services.gives[ITEMS] = shelf(_library(1000, set(range(1000))))
    for start in range(0, 1000, 200):
        await _open(authed_client, start=start, limit=200)
        await _open(authed_client, limit=0)
    readings = [url.params["StartIndex"] for url in services.asked if "StartIndex" in url.params]
    assert readings == ["0", "200", "400", "600", "800"]
    assert services.times_asked(ITEMS) == 10


async def test_another_question_is_another_list(services, authed_client):
    services.gives[ITEMS] = shelf([_film(1), _film(2, "fre"), _film(3, "eng") | {"ParentId": "Test"}])
    asked = [
        {"status": "complete"}, {"languages": "eng"}, {"type": "Episode"}, {"search": "Test"}, {"library": "Test"},
        {"languages": "fre,eng", "status": "complete"},
    ]
    assert [_numbers(await _open(authed_client, **one)) for one in [{}, *asked]] == [[1, 3], [2], [1, 2], [], [1, 3], [3], []]
    assert _numbers(await _open(authed_client, STREAMS)) == [3]
    assert _numbers(await _open(authed_client, STREAMS, stream_type="audio")) == []


async def test_a_title_completed_or_deleted_leaves_its_place(services, authed_client):
    """The page shows the titles as they are now. What the next pages held moves up: none is skipped."""
    films = _library(300, set(range(300)))
    services.gives[ITEMS] = shelf(films)
    await _open(authed_client, limit=5)
    films[0] = _film(0, "fre")
    del films[2:4]
    pages = [await _open(authed_client, start=start, limit=5) for start in (0, 5)]
    assert [_numbers(page) for page in pages] == [[1, 4, 5, 6, 7], [8, 9, 10, 11, 12]]
    assert pages[1]["total"] == 297


async def test_a_list_is_remembered_a_few_minutes(services, authed_client, clock):
    films = _library(3, {0, 1, 2})
    services.gives[ITEMS] = shelf(films)
    await _open(authed_client)
    films.append(_film(3))
    clock.now += 299
    assert _numbers(await _open(authed_client)) == [0, 1, 2]
    clock.now += 1
    assert _numbers(await _open(authed_client)) == [0, 1, 2, 3]


async def test_the_lists_do_not_pile_up(services, authed_client):
    services.gives[ITEMS] = shelf(_library(3, {0}))
    for number in range(20):
        await _open(authed_client, search=f"Movie {number}")
    assert len(_listing._listings) == 8


@pytest.mark.parametrize("page", [LIBRARY, STREAMS])
async def test_a_media_server_that_stops_halfway_is_asked_again(services, authed_client, clock, page):
    """What it gave before is shown, and the number is not passed off as the true one. Who follows the count
    hears of it, and does not make it start over at once."""
    films = _library(450, set(range(450)))
    services.gives[ITEMS] = shelf(films, after=200, then=503)
    answer = await _open(authed_client, page, start=150, limit=100)
    assert (_numbers(answer), answer["total"], answer["counting"], answer["partial"]) == ([*range(150, 200)], 200, False, True)
    asked = len(services.asked)
    assert (await _open(authed_client, page, limit=0)) == {"items": [], "total": 200, "counting": False, "partial": True}
    assert len(services.asked) == asked

    services.gives[ITEMS] = shelf(films)
    clock.now += 10
    answer = await _open(authed_client, page, start=150, limit=100)
    assert (_numbers(answer), answer["total"], answer["partial"]) == ([*range(150, 250)], 450, False)


@pytest.mark.parametrize("total", [None, 0])
async def test_a_media_server_that_announces_no_total(services, authed_client, total):
    whole = shelf(_library(450, set(range(450))))
    services.gives[ITEMS] = lambda request: whole(request) | {"TotalRecordCount": total}
    answer = await _open(authed_client, start=400, limit=100)
    assert (_numbers(answer), answer["total"], answer["partial"]) == ([*range(400, 450)], 450, False)


@pytest.mark.parametrize("page", [LIBRARY, STREAMS])
async def test_a_full_page_does_not_wait_for_the_end_of_the_library(services, authed_client, monkeypatch, page):
    """It says that the number is still growing, then the true one. Two who ask at once share one reading."""
    services.gives[ITEMS] = shelf(_library(1000, set(range(1000))))
    slow = asyncio.Event()

    async def answer(request: httpx.Request) -> httpx.Response:
        if int(request.url.params.get("StartIndex", 0)) >= 200:
            await slow.wait()
        return services.answer(request)

    async with asyncio.timeout(20), httpx.AsyncClient(transport=httpx.MockTransport(answer), base_url=EMBY) as client:
        monkeypatch.setattr(http_client, "_internal_client", client)
        first, count, last = [
            asyncio.create_task(_open(authed_client, page, **asked))
            for asked in ({"limit": 50}, {"limit": 0}, {"start": 950, "limit": 50})
        ]
        first = await first
        assert (_numbers(first), first["total"], first["counting"], first["partial"]) == ([*range(50)], 200, True, False)
        assert (await count)["items"] == []
        assert not last.done()
        slow.set()
        last = await last
        assert (_numbers(last), last["total"], last["counting"]) == ([*range(950, 1000)], 1000, False)
        assert (await _open(authed_client, page, limit=0)) == {"items": [], "total": 1000, "counting": False, "partial": False}
    assert sum(url.params.get("StartIndex") == "0" for url in services.asked) == 1
