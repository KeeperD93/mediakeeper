"""Stand-in media server and history rows for the relink tests.

Shared by the pairing tests and the store tests next door: both need a server
that answers like the real one — a loose search, an episode listing, and the
title it now reports for a series.
"""
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from models.playback_stats import PlaybackSession
from services.stats_aggregator.recreated import repair_recreated_items

CLIENT = "services.stats_aggregator.recreated._repair.get_internal_client"
SOURCE = "services.stats_aggregator.recreated._repair.get_active_media_source"
EMBY = {"source": "emby", "url": "http://emby.test", "api_key": "k"}
# What a title lasts, on both sides, unless a test says otherwise.
RUNTIME = 1400 * 10_000_000


def _loose(name):
    """A title reduced to its letters and digits, as a loose search compares."""
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def _title(number):
    """The title an episode bears on both sides, unless a test says otherwise."""
    return f"Test Story {number}"


def _answer(payload, status=200):
    return SimpleNamespace(status_code=status, json=lambda: payload)


def _client(*, alive=(), series=(), episodes=(), movies=(), names=None):
    """Stand-in media server.

    ``alive`` are the ids it still knows, ``series``/``movies`` what a search by
    name returns, ``episodes`` the episode list of a series, or of each by its id,
    ``names`` the title it reports for a series id. What it lists lasts ``RUNTIME``
    by default, and an episode bears the title of its number.
    """
    names = names or {}
    movies = [{"RunTimeTicks": RUNTIME, **item} for item in movies]

    async def get(endpoint, params=None, headers=None):
        params = params or {}
        if endpoint.endswith("/Items") and "Ids" in params:
            asked = params["Ids"].split(",")
            known = [i for i in asked if i in alive]
            # A single id is also how the caller reads a series' current name.
            if len(asked) == 1 and asked[0] in names:
                return _answer({"Items": [{"Id": asked[0], "Name": names[asked[0]]}]})
            return _answer({"Items": [{"Id": i} for i in known]})
        if endpoint.endswith("/Items"):
            wanted = params.get("IncludeItemTypes")
            pool = series if wanted == "Series" else movies
            # The real server searches loosely: asking for "Test Series"
            # returns "Test-Series" (checked against the instance). It gives longer
            # names too, and looks into the original title.
            term = _loose(params.get("SearchTerm"))
            hits = [i for i in pool if term in f"{_loose(i['Name'])} {_loose(i.get('OriginalTitle'))}"]
            return _answer({"Items": hits})
        if "/Episodes" in endpoint:
            limit = params.get("Limit")
            listed = episodes[endpoint.split("/")[-2]] if isinstance(episodes, dict) else episodes
            listed = [{"RunTimeTicks": RUNTIME, "Name": _title(item["IndexNumber"]), **item} for item in listed]
            return _answer({"Items": listed[:int(limit) if limit else None]})
        return _answer({}, status=404)

    return SimpleNamespace(get=AsyncMock(side_effect=get))


def _episode(
    session_key, item_id, season, number, series_name="Test Series", file_name=None, runtime=RUNTIME, title=None,
):
    """One play of an episode. ``file_name`` is None on the plays recorded before
    the collector kept it, ``runtime`` 0 on those imported from another tool."""
    return PlaybackSession(
        session_key=session_key,
        user_id="u1",
        user_name="User One",
        item_id=item_id,
        item_name=title or _title(number),
        item_type="Episode",
        series_name=series_name,
        season_number=season,
        episode_number=number,
        file_name=file_name,
        duration_ticks=runtime,
        library_name="Series",
    )


def _movie(session_key, item_id, name="Test Movie", file_name=None, runtime=RUNTIME):
    return PlaybackSession(
        session_key=session_key,
        user_id="u1",
        user_name="User One",
        item_id=item_id,
        item_name=name,
        item_type="Movie",
        file_name=file_name,
        duration_ticks=runtime,
        library_name="Movies",
    )


async def _run(db, client, **kwargs):
    with patch(SOURCE, AsyncMock(return_value=EMBY)), patch(CLIENT, return_value=client):
        return await repair_recreated_items(db, **kwargs)
