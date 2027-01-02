"""TMDB as the names of files ask it, at the level of its addresses, and a selection to name."""
import asyncio
import re
from pathlib import PurePosixPath

import pytest

from services import tmdb
from services.media_manager.release_tags import DEFAULT_TAGS
from services.media_names import _catalogue, propose
from services.media_names._catalogue import Catalogue
from services.media_names._proposal import Asked, Proposal
from services.media_names._selection import Place


class _Answer:
    def __init__(self, body: dict, status_code: int = 200):
        self._body, self.status_code = body, status_code

    def json(self) -> dict:
        return self._body


class FakeTmdb:
    """A few series and films, and the questions asked."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.status_code = 200
        # Title, title of origin, first day on air, then the number of episodes of each season.
        self.series = {
            1: ("Test Show", "Test Show", "2005-03-01", {1: 9, 2: 12, 3: 5}),
            2: ("Le Spectacle", "The Spectacle", "2019-01-01", {1: 3}),
            3: ("Test Daily", "Test Daily", "2023-01-01", {2023: 28, 2024: 28}),
            4: ("Test Future", "Test Future", "2999-01-01", {1: 2}),
            5: ("24", "24", "2001-11-06", {1: 24}),
        }
        # Another order of a series: its name, its kind, then the episodes of each of its seasons.
        self.orders: dict[int, tuple[str, int, dict[int, int]]] = {}
        self.films = {
            10: ("Test Movie", "Test Movie", "2019-05-01"),
            11: ("Test Movie", "Test Movie", "1984-05-01"),
            12: ("Le Voyage", "旅", "2001-07-20"),
            13: ("Action", "Action", "1999-01-01"),
        }

    async def get(self, url: str, *, params: dict, headers: dict) -> _Answer:
        path = url.removeprefix(tmdb.TMDB_BASE)
        await asyncio.sleep(0)
        self.asked.append(path if "query" not in params else f"{path}?{params['query']}")
        if self.status_code != 200:
            return _Answer({"status_message": "refused"}, self.status_code)
        if path.startswith("/search/"):
            return _Answer({"results": self._search(path, params)})
        if path.endswith("/episode_groups"):
            order = self.orders.get(int(path.split("/")[2]))
            return _Answer({"results": [{"id": path.split("/")[2], "name": order[0], "type": order[1]}] if order else []})
        if path.startswith("/tv/episode_group/"):
            return _Answer({"groups": [
                {"name": f"Season {season}", "order": season, "episodes": [
                    {"name": f"Elsewhere {season}.{n}", "air_date": "", "order": n - 1} for n in range(count, 0, -1)
                ]} for season, count in self.orders[int(path.split("/")[-1])][2].items()
            ]})
        number, _, season = path.removeprefix("/tv/").partition("/season/")
        _, _, first, seasons = self.series[int(number)]
        if not season:
            return _Answer({"seasons": [
                {"season_number": n, "episode_count": count, "air_date": f"{n if n > 1900 else int(first[:4]) + n - 1}-03-01"}
                for n, count in seasons.items()
            ]})
        if int(season) not in seasons:
            return _Answer({"status_message": "not found"}, 404)
        year = int(season) if int(season) > 1900 else int(first[:4]) + int(season) - 1
        return _Answer({"episodes": [
            {"episode_number": n, "name": f"Part {season}.{n}", "air_date": f"{year}-03-{n:02d}"}
            for n in range(1, seasons[int(season)] + 1)
        ]})

    def _search(self, path: str, params: dict) -> list[dict]:
        is_film = path == "/search/movie"
        known = self.films if is_film else self.series
        year = params.get("primary_release_year" if is_film else "first_air_date_year")
        words = re.findall(r"\w+", params["query"].lower())
        return [
            {
                "id": n, "title" if is_film else "name": title, "original_title" if is_film else "original_name": origin,
                "release_date" if is_film else "first_air_date": day, "overview": "x",
            }
            for n, (title, origin, day, *_) in known.items()
            if all(word in f"{title} {origin}".lower() for word in words) and (not year or day.startswith(str(year)))
        ]


@pytest.fixture
def fake_tmdb(monkeypatch) -> FakeTmdb:
    fake = FakeTmdb()
    monkeypatch.setattr(tmdb, "_cached_key", "test-key")
    monkeypatch.setattr(tmdb, "get_external_client", lambda: fake)
    _catalogue._ANSWERS.clear()
    return fake


def place(path: str) -> Place:
    """A path below the folder of the media."""
    return Place("media", PurePosixPath(path).parts[:-1], PurePosixPath(path).name)


async def proposed(
    db, paths: list[str], *, files: dict[int, dict] | None = None, there: dict | None = None, questions: int = 60,
    language: str = "fr-FR", **asked,
) -> Proposal:
    """The proposal for these files: ``files`` is what was decided by hand for some, ``there`` the names already in folders."""
    catalogue = Catalogue(db, language, questions)
    await catalogue.open()
    request = Asked(files=[{"path": path, **(files or {}).get(i, {})} for i, path in enumerate(paths)], **asked)
    neighbours = {("media", *PurePosixPath(folder).parts): names for folder, names in (there or {}).items()}
    return await propose(request, [place(path) for path in paths], neighbours, catalogue, DEFAULT_TAGS, language, "2027-01-01")
