"""A media server whose libraries a test fills, empties and breaks, and the hourly pass over it."""
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy import select

from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from services.stats_aggregator.libraries import refresh_library_cache

REFRESH = "services.stats_aggregator.libraries._refresh"
SOURCE = {"source": "emby", "url": "http://media.test", "api_key": "k"}
START = datetime(2026, 6, 1, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)
SECOND = 10_000_000


def film(number: int, **more) -> dict:
    return {
        "Id": f"f{number}", "Type": "Movie", "Name": f"Test Movie {number}", "RunTimeTicks": (6000 + 7 * number) * SECOND,
        "MediaSources": [{"Size": 10}], **more,
    }


def episode(number: int, season: int = 1, series: str = "s1", **more) -> dict:
    return {
        "Id": f"{series}-{season}-{number}", "Type": "Episode", "Name": f"Story {season} {number}", "SeriesId": series,
        "SeriesName": f"Test Series {series}", "ParentIndexNumber": season, "IndexNumber": number,
        "RunTimeTicks": (1300 + 50 * season + 7 * number) * SECOND, "PremiereDate": "2010-03-01T00:00:00.0000000Z",
        "MediaSources": [{"Size": 10}], **more,
    }


def dealt_anew(*items: dict) -> list[dict]:
    """The same titles on a media server installed again: each under another id."""
    return [{**item, "Id": f"new-{item['Id']}"} for item in items]


class MediaServer:
    """``titles``: by library id. ``refuses``: whether it answers 503 to a request, given its
    parameters; it can raise, or give the answer, instead."""

    def __init__(self, **titles: list[dict]) -> None:
        self.titles = titles
        self.types = {library: "movies" if library.startswith("films") else "tvshows" for library in titles}
        self.names: dict[str, str] = {}
        # The language each names its titles in; none, that of the server.
        self.languages = dict.fromkeys(titles, "fr")
        self.own_language = "en"
        self.refuses = lambda params: False
        self.between_pages = lambda: None

    async def get(self, url: str, params: dict | None = None, headers: dict | None = None, timeout: float | None = None):
        if url.endswith("/Library/VirtualFolders"):
            return _answer([
                {
                    "ItemId": library, "Name": self.names.get(library, library), "CollectionType": self.types.get(library),
                    "LibraryOptions": {"PreferredMetadataLanguage": self.languages.get(library, "fr")},
                }
                for library in self.titles
            ])
        if url.endswith("/System/Configuration"):
            if self.own_language is None:
                return _answer({}, 503)
            return _answer({"PreferredMetadataLanguage": self.own_language})
        if refusal := self.refuses(params):
            return _answer({}, 503) if refusal is True else refusal
        kinds = params["IncludeItemTypes"].split(",")
        items = [item for item in self.titles[params["ParentId"]] if item["Type"] in kinds]
        start = params.get("StartIndex", 0)
        answer = _answer({"Items": items[start:start + params["Limit"]], "TotalRecordCount": len(items)})
        if params["Limit"]:
            self.between_pages()
        return answer


def _answer(payload, status: int = 200) -> SimpleNamespace:
    return SimpleNamespace(status_code=status, json=lambda: payload)


def pages(params: dict) -> bool:
    return params["Limit"] > 0


def asks_which_it_is(params: dict) -> bool:
    """Of a library whose name changed, before its pages are read."""
    return pages(params) and "StartIndex" not in params


@contextmanager
def answering(server: MediaServer, repair=None):
    """The hourly pass asks ``server``. Yields its clock. ``repair``: what heals the names of the plays."""
    with patch(f"{REFRESH}.get_active_media_source", AsyncMock(return_value=SOURCE)), \
         patch(f"{REFRESH}.get_internal_client", return_value=server), \
         patch(f"{REFRESH}.repair_library_names", repair or AsyncMock()), \
         patch(f"{REFRESH}.datetime") as clock:
        yield clock


async def read(db, server: MediaServer, at: datetime = START, times: int = 1) -> datetime:
    """The hourly pass, ``times`` in a row from ``at``. Returns when the next one is due."""
    with answering(server) as clock:
        for _ in range(times):
            clock.now.return_value = at
            await refresh_library_cache(db)
            at += HOUR
    return at


async def titles(db, **where) -> list[LibraryTitle]:
    rows = await db.scalars(
        select(LibraryTitle).filter_by(**where).order_by(LibraryTitle.name, LibraryTitle.id).execution_options(populate_existing=True)
    )
    return list(rows)


async def library(db, library_id: str) -> LibraryCache | None:
    return await db.scalar(
        select(LibraryCache).where(LibraryCache.lib_id == library_id).execution_options(populate_existing=True)
    )
