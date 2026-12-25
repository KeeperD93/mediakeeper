"""What a Continue Watching card carries: the image Emby really holds, the
progress of the item being resumed, which episode is next, and which items are
dropped."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from services.portal.available_continue import get_continue_watching

MODULE = "services.portal.available_continue"


def _fake_client(raw, series=()):
    """Stand-in Emby: the viewer's resumable items, then the series behind them.
    Only the series call carries ``Ids``, which tells the two apart."""
    series_by_id = {s["Id"]: s for s in series}

    async def _get(_url, params=None, **_kwargs):
        asked = [one for one in str((params or {}).get("Ids", "")).split(",") if one]
        if not asked:
            return SimpleNamespace(status_code=200, json=lambda: {"Items": raw})
        items = [series_by_id[one] for one in asked if one in series_by_id]
        return SimpleNamespace(status_code=200, json=lambda: {"Items": items})

    return SimpleNamespace(get=AsyncMock(side_effect=_get))


async def _cards(raw, series=()):
    with patch(f"{MODULE}.get_internal_client", return_value=_fake_client(raw, series)), \
         patch(f"{MODULE}.get_active_media_source", AsyncMock(return_value={"source": "emby"})), \
         patch(f"{MODULE}.get_emby_public_url", return_value="http://emby.test"), \
         patch(f"{MODULE}.get_emby_server_id", AsyncMock(return_value="SRV-1")), \
         patch("services.portal.available._get_config",
               AsyncMock(return_value=("http://emby.test", "k"))):
        return await get_continue_watching(AsyncMock(), emby_user_id="EMBY-1")


def _movie(item_id="MOVIE-1", *, image_tags=None, backdrops=None, tmdb="12345",
           user_data=None, runtime=6000):
    item = {
        "Id": item_id,
        "Type": "Movie",
        "Name": "Test Movie",
        "ProviderIds": {"Tmdb": tmdb} if tmdb else {},
        "ImageTags": image_tags if image_tags is not None else {"Primary": "p1", "Thumb": "t1"},
        "RunTimeTicks": runtime * 10_000_000,
        "UserData": user_data if user_data is not None else {"PlayedPercentage": 42.4},
    }
    if backdrops:
        item["BackdropImageTags"] = backdrops
    return item


@pytest.mark.asyncio
async def test_a_movie_carries_embys_thumbnail_and_its_progress():
    cards = await _cards([_movie(backdrops=["b1"])])
    assert len(cards) == 1
    # The thumbnail wins over the backdrop and the poster the movie also has.
    assert cards[0]["image_url"] == "/api/emby/image/MOVIE-1?type=Thumb"
    assert cards[0]["progress_percent"] == 42


@pytest.mark.asyncio
async def test_a_movie_without_a_thumbnail_falls_back_to_its_backdrop():
    cards = await _cards([_movie(image_tags={"Primary": "p1"}, backdrops=["b1"])])
    assert len(cards) == 1
    assert cards[0]["image_url"] == "/api/emby/image/MOVIE-1?type=Backdrop"


@pytest.mark.asyncio
async def test_a_movie_with_only_a_poster_shows_that_poster():
    """Last resort: the card would rather be narrow than empty."""
    cards = await _cards([_movie(image_tags={"Primary": "p1"})])
    assert len(cards) == 1
    assert cards[0]["image_url"] == "/api/emby/image/MOVIE-1?type=Primary"


@pytest.mark.asyncio
async def test_a_movie_with_only_a_backdrop_is_kept():
    cards = await _cards([_movie(image_tags={}, backdrops=["b1"])])
    assert len(cards) == 1
    assert cards[0]["image_url"] == "/api/emby/image/MOVIE-1?type=Backdrop"


@pytest.mark.asyncio
async def test_an_item_without_any_image_is_dropped():
    assert await _cards([_movie(image_tags={})]) == []


@pytest.mark.asyncio
async def test_a_movie_without_a_tmdb_match_is_kept():
    """A home video or a badly matched file still belongs in the row."""
    cards = await _cards([_movie(tmdb=None)])
    assert len(cards) == 1
    assert cards[0]["title"] == "Test Movie"


@pytest.mark.asyncio
async def test_progress_falls_back_to_the_ticks_when_emby_gives_no_percentage():
    movie = _movie(user_data={"PlaybackPositionTicks": 1500 * 10_000_000}, runtime=6000)
    cards = await _cards([movie])
    assert cards[0]["progress_percent"] == 25


@pytest.mark.asyncio
async def test_progress_is_zero_without_anything_to_go_on():
    cards = await _cards([_movie(user_data={}, runtime=0)])
    assert cards[0]["progress_percent"] == 0


@pytest.mark.asyncio
async def test_progress_never_leaves_0_100():
    cards = await _cards([
        _movie(item_id="MOVIE-1", user_data={"PlayedPercentage": 140}),
        _movie(item_id="MOVIE-2", user_data={"PlayedPercentage": -5}),
    ])
    assert [c["progress_percent"] for c in cards] == [100, 0]


@pytest.mark.asyncio
async def test_an_episode_becomes_its_series_and_says_which_episode_is_next():
    episode = {
        "Id": "EP-1",
        "Type": "Episode",
        "Name": "The Test Episode",
        "SeriesId": "SERIES-1",
        "SeriesName": "Test Series",
        "ParentIndexNumber": 2,
        "IndexNumber": 2,
        "RunTimeTicks": 2400 * 10_000_000,
        "UserData": {"PlayedPercentage": 10},
        "ImageTags": {},
    }
    series = {
        "Id": "SERIES-1",
        "Type": "Series",
        "Name": "Test Series",
        "ProviderIds": {"Tmdb": "54321"},
        "ImageTags": {"Primary": "p1", "Thumb": "t1"},
    }
    cards = await _cards([episode], series=[series])

    assert len(cards) == 1
    card = cards[0]
    assert card["title"] == "Test Series"
    assert card["emby_item_id"] == "SERIES-1"
    # The series' image, not the episode's — the card stands for the show.
    assert card["image_url"] == "/api/emby/image/SERIES-1?type=Thumb"
    assert (card["season_number"], card["episode_number"]) == (2, 2)
    assert card["episode_title"] == "The Test Episode"
    # The progress is the episode's, never the series'.
    assert card["progress_percent"] == 10


@pytest.mark.asyncio
async def test_an_episode_whose_series_emby_does_not_answer_for_is_dropped():
    episode = {
        "Id": "EP-1", "Type": "Episode", "Name": "The Test Episode",
        "SeriesId": "SERIES-GONE", "SeriesName": "Test Series",
        "ImageTags": {}, "UserData": {},
    }
    assert await _cards([episode]) == []
