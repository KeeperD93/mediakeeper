"""The search for duplicates reads the library page after page: asked for at once, a large one takes
hundreds of megabytes of memory."""
from unittest.mock import AsyncMock

import pytest
from _duplicates_bench import movie
from _subtitle_fakes import _FakeResponse

from services.emby import library


class PagedServer:
    """A media server that answers with the items it is asked for, and counts them all."""

    def __init__(self, items: list[dict], refused_from: int | None = None) -> None:
        self.items, self.refused_from = items, refused_from
        self.pages: list[int] = []
        self.while_waiting = lambda: None

    async def get(self, _url, params, **_kwargs):
        self.while_waiting()
        start, limit = int(params.get("StartIndex", 0)), int(params.get("Limit", len(self.items)))
        if self.refused_from is not None and start >= self.refused_from:
            return _FakeResponse(503, {})
        page = self.items[start:start + limit]
        self.pages.append(len(page))
        return _FakeResponse(200, {"Items": page, "TotalRecordCount": len(self.items)})


@pytest.fixture
def serve(monkeypatch):
    def install(server: PagedServer) -> PagedServer:
        monkeypatch.setattr(library, "_get_emby_config", AsyncMock(return_value=("http://emby.test", "key")))
        monkeypatch.setattr(library, "get_internal_client", lambda: server)
        return server
    return install


def _films(count: int) -> list[dict]:
    return [movie(n, f"/media/{n}.mkv", tmdb=str(n)) for n in range(count)]


@pytest.mark.asyncio
async def test_two_copies_are_found_however_far_apart_the_server_lists_them(db_session, serve):
    films = _films(2 * library.DUPLICATES_PAGE + 3)
    films[-1] = movie("again", "/media/again.mkv", tmdb="0")
    server = serve(PagedServer(films))
    steps = []

    found = await library.scan_duplicates(db_session, lambda *step: steps.append(step[:2]))

    assert [(title["id"], [source["path"] for source in title["sources"]]) for title in found] == [
        ("0", ["/media/0.mkv", "/media/again.mkv"]),
    ]
    assert server.pages == [library.DUPLICATES_PAGE, library.DUPLICATES_PAGE, 3]
    assert steps == sorted(steps) and steps[-1] == (len(films), len(films))


@pytest.mark.asyncio
async def test_a_page_that_does_not_come_tells_nothing_of_the_library(db_session, serve):
    films = _films(library.DUPLICATES_PAGE + 1)
    films[1] = movie("again", "/media/again.mkv", tmdb="0")
    serve(PagedServer(films, refused_from=library.DUPLICATES_PAGE))

    assert await library.scan_duplicates(db_session) is None


@pytest.mark.asyncio
async def test_no_connection_waits_for_the_media_server(db_session, serve):
    server = serve(PagedServer(_films(2)))
    held = []
    server.while_waiting = lambda: held.append(db_session.in_transaction())
    await db_session.connection()  # as after the settings were read

    assert await library.scan_duplicates(db_session) == []

    assert held == [False]
