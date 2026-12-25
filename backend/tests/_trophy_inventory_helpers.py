"""Titles on the shelves, by hand or in the database, for the trophies of whole seasons, series and libraries."""
from datetime import UTC, datetime, timedelta
from itertools import count

from sqlalchemy import insert, update

from constants.libraries import SETTLED_READINGS
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache
from services.portal.trophy_rules import RULES, Inventory, Library, Play, Player
from services.title_evidence import plain
from tests._trophy_rule_helpers import a_play, player_of

NOW = datetime(2026, 6, 15, 12, tzinfo=UTC)
HOUR, DAY = timedelta(hours=1), timedelta(days=1)
LONG_AGO = datetime(2024, 1, 1, tzinfo=UTC)
SECOND = 10_000_000
_ids = count(1)


def held_episode(number: int | None, season: int | None = 1, series: str = "Test Series", **fields) -> LibraryTitle:
    """One that came out and arrived long ago, in the library « shows »."""
    slug = plain(series)
    return LibraryTitle(**{
        "id": next(_ids), "library_id": "shows", "item_id": f"{slug}-{season}-{number}", "item_type": "Episode",
        "name": f"Story {season} {number}", "series_id": slug, "series_key": slug, "season_number": season,
        "episode_number": number, "last_episode_number": None, "runtime_ticks": (1300 + 7 * (number or 0)) * SECOND, "tmdb_id": None,
        "released_at": LONG_AGO, "arrived_at": LONG_AGO, "missed_readings": 0, **fields,
    })


def held_film(number: int, **fields) -> LibraryTitle:
    """One with a number of its own, in the library « films »."""
    return held_episode(None, **{
        "library_id": "films", "item_id": f"film-{number}", "item_type": "Movie", "name": f"Test Movie {number}",
        "series_id": None, "series_key": None, "season_number": None, "runtime_ticks": (6000 + 7 * number) * SECOND,
        "tmdb_id": 9000 + number, "released_at": None, **fields,
    })


def a_season(*numbers: int, **fields) -> list[LibraryTitle]:
    return [held_episode(number, **fields) for number in numbers]


def seen(title: LibraryTitle, start: datetime = NOW - 30 * DAY, *, lasts: timedelta = HOUR / 2, **fields) -> Play:
    """The play that brought this very title to its end."""
    return a_play(start, **{
        "session_key": f"play-{title.id}", "item_id": title.item_id, "item_type": title.item_type, "item_name": title.name,
        "series_id": title.series_id, "series_name": title.series_key, "season_number": title.season_number,
        "episode_number": title.episode_number, "length_ticks": title.runtime_ticks,
        "ended_at": start + lasts, "completed_at": start + lasts, **fields,
    })


def a_library(lib_id: str = "shows", kind: str | None = "tvshows", **fields) -> Library:
    """Read an hour ago, and every hour of the week before."""
    return Library(**{
        "lib_id": lib_id, "collection_type": kind, "listed_at": NOW - HOUR, "complete_readings": SETTLED_READINGS,
        "quiet_readings": SETTLED_READINGS, **fields,
    })


def before(titles: list[LibraryTitle], plays: list[Play], *libraries: Library, **fields) -> Player:
    """Alice with these plays, on ``NOW``, in front of these titles."""
    inventory = {"titles": titles, "libraries": libraries or [a_library()], "has_aged": True, **fields}
    return player_of(plays, now=NOW, inventory=Inventory(**inventory))


def count_of(key: str, titles: list[LibraryTitle], plays: list[Play], *libraries: Library, **fields) -> int | None:
    """What the rule answers, ``None`` when it cannot tell."""
    progress = RULES[key].read(before(titles, plays, *libraries, **fields))
    return progress and progress.value


def in_a_row(titles: list[LibraryTitle], gap: timedelta = HOUR, **fields) -> list[Play]:
    """One play of each, started ``gap`` apart."""
    return [seen(title, NOW - 30 * DAY + n * gap, **fields) for n, title in enumerate(titles)]


async def shelve(db, *titles: LibraryTitle) -> None:
    """In the database, as listed by the hourly pass."""
    columns = [column.key for column in LibraryTitle.__table__.columns if column.key != "id"]
    if titles:
        await db.execute(insert(LibraryTitle), [{key: getattr(title, key) for key in columns} for title in titles])


async def as_known_for_long(db, since: datetime = LONG_AGO) -> None:
    """The libraries read so far, as if they had been every hour since."""
    await db.execute(update(LibraryCache).values(complete_readings=SETTLED_READINGS, quiet_readings=SETTLED_READINGS))
    await db.execute(update(LibraryTitle).values(arrived_at=since))
    await db.commit()
