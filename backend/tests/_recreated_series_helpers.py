"""Several series, of one name or not, as the media server lists them and as the history knows them."""
from collections.abc import Callable, Iterable
from datetime import UTC, datetime

from sqlalchemy import delete, select

from constants.playback import TICKS_PER_SECOND
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache, PlaybackSession
from services.stats_aggregator.libraries._listing import series_key
from tests._stats_recreated_helpers import _client, _episode, _run

SHELVED_AT = datetime(2026, 1, 1, tzinfo=UTC)
MINUTES = 45 * 60


def untitled(number: int) -> str:
    return f"Episode {number}"


def sharp(_number: int) -> float:
    """Every episode of a slot lasts as long."""
    return MINUTES


def story(number: int) -> str:
    return f"Test Story {number}"


def histoire(number: int) -> str:
    """Its title in another language."""
    return f"Histoire {number}"


def of_a_file(number: int) -> float:
    """How long the file of an episode lasts: never a whole number of seconds."""
    return 1420.045 + 2.4 * number


def plays_of(
    item: str, numbers: Iterable[int], *, name: str = "Test Series", series_id: str | None = None, season: int = 1,
    title: Callable[[int], str] = untitled, seconds: Callable[[int], float] = sharp,
) -> list[PlaybackSession]:
    """One play of each, under the id ``<item>-<number>``, that is also its key."""
    plays = []
    for n in numbers:
        play = _episode(f"{item}-{n}", f"{item}-{n}", season, n, series_name=name, title=title(n), runtime=round(seconds(n) * TICKS_PER_SECOND))
        play.series_id = series_id
        plays.append(play)
    return plays


def held(
    series_id: str, numbers: Iterable[int], *, name: str = "Test Series", original: str | None = None, tmdb_id: int | None = None, season: int = 1,
    title: Callable[[int], str] = untitled, seconds: Callable[[int], float] = sharp,
) -> dict:
    """A series there is today: its episodes are ``<series_id>-<number>``."""
    return {
        "Id": series_id, "Name": name, "OriginalTitle": original, "ProviderIds": {"Tmdb": str(tmdb_id)} if tmdb_id else {}, "episodes": [{
            "Id": f"{series_id}-{n}", "ParentIndexNumber": season, "IndexNumber": n, "Name": title(n),
            "RunTimeTicks": round(seconds(n) * TICKS_PER_SECOND),
        } for n in numbers],
    }


async def read(db, lib_id: str = "shows", **fields) -> None:
    """The library as the last reading left it: whole, with nothing new."""
    await db.merge(LibraryCache(**{
        "id": sum(map(ord, lib_id)), "lib_id": lib_id, "name": lib_id, "collection_type": "tvshows", "listed_at": SHELVED_AT,
        "updated_at": SHELVED_AT, "complete_readings": 9, "quiet_readings": 1, **fields,
    }))
    await db.commit()


async def shelve(db, *library: dict, library_id: str = "shows") -> None:
    """As the hourly pass lists them, just before the relink."""
    await db.execute(delete(LibraryTitle).where(LibraryTitle.library_id == library_id))
    db.add_all([LibraryTitle(
        library_id=library_id, item_id=episode["Id"], item_type="Episode", name=episode["Name"], series_id=series["Id"],
        series_key=series_key(series["Name"]), season_number=episode["ParentIndexNumber"], episode_number=episode["IndexNumber"],
        runtime_ticks=episode["RunTimeTicks"], arrived_at=SHELVED_AT, missed_readings=0,
    ) for series in library for episode in series["episodes"]])
    await db.commit()


async def shelve_films(db, *films: dict, library_id: str = "shows") -> None:
    """Films a search gives, as the same pass lists them."""
    db.add_all([LibraryTitle(
        library_id=library_id, item_id=film["Id"], item_type="Movie", name=film["Name"], runtime_ticks=film.get("RunTimeTicks"),
        arrived_at=SHELVED_AT, missed_readings=0,
    ) for film in films])
    await db.commit()


def server_of(*library: dict):
    return _client(
        alive=[episode["Id"] for series in library for episode in series["episodes"]], names={series["Id"]: series["Name"] for series in library},
        series=[{key: value for key, value in series.items() if key != "episodes"} for series in library],
        episodes={series["Id"]: series["episodes"] for series in library},
    )


async def next_pass(db, *library: dict, plays: Iterable[PlaybackSession] = (), **reading) -> dict:
    """An hour later: the libraries are read, then the plays relinked."""
    await shelve(db, *library)
    await read(db, **reading)
    return await relink(db, plays, *library)


async def relink(db, plays: Iterable[PlaybackSession], *library: dict) -> dict:
    db.add_all(plays)
    await db.commit()
    return await _run(db, server_of(*library), apply=True)


async def history(db, start: str = "") -> dict[str, tuple[str, str | None, str | None]]:
    """``{key: (id, name and id of the series)}``"""
    rows = await db.execute(
        select(PlaybackSession.session_key, PlaybackSession.item_id, PlaybackSession.series_name, PlaybackSession.series_id)
        .where(PlaybackSession.session_key.startswith(start)).order_by(PlaybackSession.id)
    )
    return {key: tuple(values) for key, *values in rows}
