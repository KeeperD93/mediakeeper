"""A media server and a history, for the fill of what the plays never kept of their titles."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy import select

from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.stats_aggregator import _media_server, play_titles, repair_play_titles

EMBY = {"source": "emby", "url": "http://emby.test", "api_key": "k"}
TICK = 10_000_000
HOUR = 3600 * TICK
EPISODE = {"Type": "Episode", "Name": "An episode", "SeriesId": "SERIES-1", "SeriesName": "Test Series"}


def a_server(items=(), episodes=None, fail_from=None, status=200, refused=None, empty=False):
    """A media server holding ``items``, and for each series of ``episodes`` its listing.

    ``fail_from`` is the number of the call it stops answering at; ``status`` is what it answers to
    the calls whose number is in ``refused``, to all of them by default; ``empty`` answers, with nothing.
    """
    held = {item["Id"]: item for item in items}
    asked = []

    async def get(url, params=None, **_kwargs):
        asked.append(url.removeprefix("http://emby.test"))
        if fail_from and len(asked) >= fail_from:
            raise ConnectionError("Test server down")
        if empty:
            answer = []
        elif "Ids" in params:
            answer = [held[item_id] for item_id in params["Ids"].split(",") if item_id in held]
        else:
            answer = (episodes or {}).get(url.split("/")[-2], [])
        code = status if refused is None or len(asked) in refused else 200
        return SimpleNamespace(status_code=code, json=lambda: {"Items": answer})

    return SimpleNamespace(get=AsyncMock(side_effect=get), asked=asked)


def an_episode(key: str, item_id: str, **fields) -> PlaybackSession:
    return PlaybackSession(**{
        "session_key": key, "user_id": "u1", "user_name": "Alice", "item_id": item_id,
        "item_name": "An episode", "item_type": "Episode", "series_name": "Test Series",
        "season_number": 1, "episode_number": 1, "started_at": datetime(2026, 1, 1, 20, tzinfo=UTC), **fields,
    })


def an_import(key: str, item_id: str, seconds: int = 3600, **fields) -> PlaybackSession:
    return an_episode(f"js_{key}", item_id, **{
        "item_type": "Movie", "series_name": None, "season_number": None, "episode_number": None,
        "duration_ticks": 0, "position_ticks": seconds * TICK, "watched_seconds": seconds,
        "exclusive_seconds": seconds, **fields,
    })


def a_known_film(item_id: str, name: str = "An episode", tmdb_id: int = 1, **fields) -> EmbyTmdbIndex:
    """A film as the title index of the library holds it."""
    return EmbyTmdbIndex(**{"emby_item_id": item_id, "tmdb_id": tmdb_id, "media_type": "movie", "title": name, **fields})


async def repair(db, server) -> dict:
    with patch.object(play_titles, "get_active_media_source", AsyncMock(return_value=EMBY)), \
         patch.object(_media_server, "get_internal_client", return_value=server):
        return await repair_play_titles(db)


async def by_key(db, column) -> dict:
    return dict((await db.execute(select(PlaybackSession.session_key, column))).all())
