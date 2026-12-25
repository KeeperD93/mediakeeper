"""The grid of the subtitles of a series, episode by episode."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.opensubtitles import get_series_matrix, matrix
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
