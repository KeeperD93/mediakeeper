"""The grid of the subtitles of a series, episode by episode."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.opensubtitles import get_series_matrix, matrix
from tests._answering_services import (  # noqa: F401 -- fixture
    each_failure,
    services,
    shelf,
)
from tests._subtitle_fakes import _FakeResponse

SEASONS, A_SEASON = 13, 50
EPISODES = [
    {
        "Id": f"{season}-{number}", "Name": f"Episode {number}", "ParentIndexNumber": season, "IndexNumber": number,
        "MediaSources": [{"MediaStreams": [{"Type": "Subtitle", "Codec": "subrip", "Language": "fre"}] if season > 10 else []}],
    }
    for season in range(1, SEASONS + 1) for number in range(1, A_SEASON + 1)
]


@pytest.fixture
def series(monkeypatch):
    """A media server that holds one very long series, and refuses the page from ``refused`` on."""
    server = SimpleNamespace(refused=None, total=len(EPISODES))

    async def get(url, params=None, **_):
        if params is None:
            return _FakeResponse(200, {"Name": "Test Show"})
        start = int(params.get("StartIndex", 0))
        if start == server.refused:
            return _FakeResponse(503, {})
        return _FakeResponse(200, {
            "Items": EPISODES[start:start + int(params["Limit"])], "TotalRecordCount": server.total,
        })

    monkeypatch.setattr(matrix, "get_internal_client", lambda: SimpleNamespace(get=get))
    monkeypatch.setattr("services.emby._get_emby_config", AsyncMock(return_value=("http://emby.test", "k")))
    return server


@pytest.mark.asyncio
@pytest.mark.parametrize("total", [len(EPISODES), 0, None])
async def test_a_very_long_series_is_shown_whole(series, total):
    """Whether the server announces how many there are or not."""
    series.total = total
    grid = await get_series_matrix(AsyncMock(), "12345", ["fre"])
    assert (grid["total_episodes"], len(grid["seasons"])) == (SEASONS * A_SEASON, SEASONS)
    assert grid["coverage"] == {"fre": 23.1}


@pytest.mark.asyncio
async def test_a_page_that_does_not_come_shows_no_partial_grid(series):
    """Part of the series would pass for the whole of it, and its percentage for the true one."""
    series.refused = 500
    grid = await get_series_matrix(AsyncMock(), "12345", ["fre"])
    assert (grid["series_name"], grid["seasons"], grid["total_episodes"]) == ("Test Show", {}, 0)


def _episode(season: int | None, number: int | None, *subtitles: tuple[str, str]) -> dict:
    return {
        "Id": f"e{season}-{number}", "Type": "Episode", "Name": f"Story {number}", "ParentId": "s1",
        "ParentIndexNumber": season, "IndexNumber": number,
        "MediaSources": [{"MediaStreams": [
            {"Type": "Audio", "Codec": "aac", "Language": "fre"},
            *({"Type": "Subtitle", "Codec": codec, "Language": language} for codec, language in subtitles),
        ]}],
    }


async def _grid(client, languages: str = "") -> dict:
    answer = await client.get("/api/subtitles/series-matrix/s1", params={"languages": languages})
    assert answer.status_code == 200
    return answer.json()


async def test_each_episode_tells_the_languages_it_has(services, authed_client):
    """In the languages of the page, or French and English. Pictures cannot be read as a text, and what is no
    numbered episode has no place in the grid."""
    services.gives |= {"/Items/s1": {"Name": "Test Show"}, "/Items": shelf([
        _episode(1, 1, ("subrip", "fr"), ("ass", "eng")), _episode(1, 2, ("PGSSUB", "fre"), ("subrip", "")),
        _episode(2, 1, ("subrip", "fra")), _episode(0, 1), _episode(1, None), _episode(None, 3),
        _episode(2, 2) | {"MediaSources": []},
    ])}
    grid = await _grid(authed_client)

    assert (grid["series_name"], grid["languages"], grid["total_episodes"]) == ("Test Show", ["fre", "eng"], 4)
    assert {
        (season, number): (episode["item_id"], episode["status"])
        for season, held in grid["seasons"].items() for number, episode in held["episodes"].items()
    } == {
        ("1", "1"): ("e1-1", {"fre": True, "eng": True}), ("1", "2"): ("e1-2", {"fre": False, "eng": False}),
        ("2", "1"): ("e2-1", {"fre": True, "eng": False}), ("2", "2"): ("e2-2", {"fre": False, "eng": False}),
    }
    assert grid["coverage"] == {"fre": 50.0, "eng": 25.0}
    assert (await _grid(authed_client, "spa"))["coverage"] == {"spa": 0}


@each_failure
async def test_a_media_server_that_fails_shows_no_episode(services, authed_client, failure):
    services.gives |= {"/Items/s1": failure, "/Items": failure}
    grid = await _grid(authed_client, "fre")
    assert (grid["seasons"], grid["total_episodes"], grid["languages"]) == ({}, 0, ["fre"])


async def test_a_series_whose_name_does_not_come_still_shows_its_episodes(services, authed_client):
    services.gives |= {"/Items/s1": 503, "/Items": shelf([_episode(1, 1, ("subrip", "fre"))])}
    grid = await _grid(authed_client, "fre")
    assert (grid["series_name"], grid["coverage"]) == ("", {"fre": 100.0})


async def test_an_episode_there_twice_is_one_episode(services, authed_client):
    """In two files: it has the languages of either, whichever comes first, and counts once."""
    text, other = ("subrip", "fre"), ("subrip", "eng")
    services.gives |= {"/Items/s1": {"Name": "Test Show"}, "/Items": shelf([
        _episode(1, 1, text) | {"Id": "first"}, _episode(1, 1) | {"Id": "second"},
        _episode(1, 2), _episode(1, 2, text) | {"Id": "other"}, _episode(1, 2, other) | {"Id": "third"},
        _episode(1, 3),
    ])}
    grid = await _grid(authed_client, "fre,eng")

    assert {number: episode["status"] for number, episode in grid["seasons"]["1"]["episodes"].items()} == {
        "1": {"fre": True, "eng": False}, "2": {"fre": True, "eng": True}, "3": {"fre": False, "eng": False},
    }
    assert (grid["total_episodes"], grid["coverage"]) == (3, {"fre": 66.7, "eng": 33.3})
