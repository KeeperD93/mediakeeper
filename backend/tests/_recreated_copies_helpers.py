"""A series and its copy in two libraries that are read for real, hour after hour, and what was played of it."""
from datetime import datetime

from models.playback_stats import PlaybackSession
from tests._library_inventory_helpers import HOUR, START, MediaServer, pages
from tests._library_inventory_helpers import read as read_libraries
from tests._recreated_series_helpers import (
    held,
    histoire,
    history,
    of_a_file,
    plays_of,
    story,
)
from tests._stats_recreated_helpers import _client, _movie, _run

TRANSLATED = "La Série d'essai"
NUMBERS = range(1, 9)
LENGTH = 60_002_500_001
# The libraries have been read for a while when something changes.
BEFORE = 6
THEN = START + BEFORE * HOUR


def watched(series_id: str = "old", **fields) -> dict:
    return held(series_id, NUMBERS, title=story, seconds=of_a_file, **fields)


def a_copy(series_id: str = "copy", name: str = TRANSLATED, **fields) -> dict:
    return held(series_id, NUMBERS, **{"name": name, "original": "Test Series", "title": histoire, "seconds": of_a_file, **fields})


def a_film(item_id: str, name: str = "Le Film d'essai") -> dict:
    return {"Id": item_id, "Type": "Movie", "Name": name, "OriginalTitle": "Test Movie", "RunTimeTicks": LENGTH}


def seen(*, at: datetime = START, library_id: str | None = None, **fields) -> list:
    plays = plays_of("old", NUMBERS, title=story, seconds=of_a_file, **fields)
    for play in plays:
        play.started_at, play.library_id = at, library_id
    return plays


def film_seen(*, library_id: str | None = None) -> PlaybackSession:
    play = _movie("k1", "old", runtime=LENGTH)
    play.started_at, play.library_id = START, library_id
    return play


async def an_hour(
    db, at: datetime, *, times: int = 1, fails: str = "", lacks: str = "", silent_on: str = "", unseen: tuple[dict, ...] = (), **libraries: list[dict],
) -> dict:
    """The libraries are read, then the plays relinked. ``fails``: the one that does not answer. ``lacks``: the one that
    announces a title more than it gives. ``silent_on``: a series the media server says nothing of. ``unseen``: what it
    holds that none of its libraries shows."""
    if lacks:
        twice = a_film("twice", "Another Movie")
        libraries[lacks] = [*libraries[lacks], twice, twice]
    server = MediaServer(**{library: [
        one for title in titles for one in ([
            {**episode, "Type": "Episode", "SeriesId": title["Id"], "SeriesName": title["Name"]} for episode in title["episodes"]
        ] if "episodes" in title else [title])
    ] for library, titles in libraries.items()})
    server.refuses = lambda params: pages(params) and params["ParentId"] == fails
    there = [*(title for titles in libraries.values() for title in titles), *unseen]
    series, films = [one for one in there if "episodes" in one], [one for one in there if "episodes" not in one]
    client = _client(
        alive=[*(episode["Id"] for one in series for episode in one["episodes"]), *(film["Id"] for film in films)],
        names={one["Id"]: one["Name"] for one in series}, movies=films,
        series=[{key: value for key, value in one.items() if key != "episodes"} for one in series],
        episodes={one["Id"]: one["episodes"] for one in series},
    )
    answer = client.get.side_effect

    async def get(url, params=None, headers=None):
        if silent_on and (params or {}).get("Ids") == silent_on:
            raise TimeoutError
        return await answer(url, params=params, headers=headers)

    client.get.side_effect = get
    for hour in range(times):
        await read_libraries(db, server, at + hour * HOUR)
        out = await _run(db, client, apply=True)
    return out


async def homes(db) -> set[str]:
    return {item_id.rsplit("-", 1)[0] for item_id, _, _ in (await history(db)).values()}
