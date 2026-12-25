"""Made-up play histories, drawn from a seed: the same seed gives the same rows every time.

They mix what a real table holds: measured plays and estimated ones, plays still open or
never dated, titles watched to the end and titles dropped, some left out of the statistics,
a media server reinstalled in between, two members on one account of it, and festive evenings
the dated trophies wait for.
"""
import random
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

from sqlalchemy import insert

from constants.libraries import SETTLED_READINGS
from models.library_title import LibraryTitle
from models.playback_stats import LibraryCache, PlaybackPauseEvent, PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.title_evidence import plain
from services.watch_hours import spread_over_hours
from tests._portal_profile_helpers import make_portal_user

TICKS = 10_000_000
FIRST_DAY = datetime(2024, 1, 1, tzinfo=UTC)
EXCLUDED = '[{"mode": "exact", "value": "Test Intro"}, {"mode": "contains", "value": "jingle"}]'
# Alice, Bob, then two members on one account of the media server.
PLAYERS = {"alice": "emby-alice", "bob": "emby-bob", "carol": "emby-shared", "dave": "emby-shared"}
# What the server called Alice before it was reinstalled: linked to nobody since.
OLD_ALICE = "emby-alice-before"

_GENRES = (
    "Horror", "Horreur", "Romance", "Family", "Adventure", "Action", "Drama", "Comedy",
    "Crime", "Mystery", "Western", "War", "Music", "History", "Fantasy", "Thriller",
    "Animation", "Documentary", "Science Fiction", "Sport", "News", "Reality", "Talk", "Short",
)
_AUDIO = ("fre", "eng", "jpn", "ger", "spa", "ita", "kor", None)
_ORIGINAL = ("fr", "en", "ja", "de", "es", "it", "ko", None)
# A play recorded before the id was kept only has the name.
_LIBRARIES = (("Films", "lib-0"), ("Test Shows", "lib-1"), (" films ", None), ("Archives", "lib-2"), (None, None))
# Halloween, Valentine's day, Easter, Christmas, a Friday the 13th, summer, New Year's Eve and Day.
_FESTIVE_DAYS = (
    (2024, 10, 31), (2025, 2, 14), (2025, 4, 20), (2024, 12, 20), (2024, 9, 13),
    (2024, 7, 14), (2024, 12, 31), (2025, 1, 1),
)


class Titles:
    """The catalogue plays are drawn from: some known to the index, some not."""

    def __init__(self, rng: random.Random, movies: int = 60, shows: int = 12) -> None:
        self.index: list[dict] = []
        self.movies = [self._movie(rng, n) for n in range(movies)]
        self.shows = [self._show(rng, n) for n in range(shows)]

    def _indexed(self, rng: random.Random, item_id: str, media_type: str, title: str) -> None:
        if rng.random() < 0.2:
            return
        self.index.append({
            "emby_item_id": item_id, "tmdb_id": 1000 + len(self.index), "media_type": media_type,
            "title": title,
            "production_year": rng.choice((None, rng.randint(1950, 2024), rng.randint(1990, 2024))),
            "original_language": rng.choice(_ORIGINAL),
            "date_created": rng.choice((None, FIRST_DAY + timedelta(days=rng.randint(-900, 500)))),
            # One film in three is part of no collection.
            "collection_id": len(self.index) // 6 if media_type == "movie" and len(self.index) % 3 else None,
            "enriched_at": FIRST_DAY,
        })

    def _movie(self, rng: random.Random, n: int) -> dict:
        name = rng.choice((f"Test Movie {n}", f"Test Movie {n}", f"A Test Christmas {n}", "Test Intro", f"Jingle {n}"))
        self._indexed(rng, f"movie-{n}", "movie", name)
        return {
            "item_id": f"movie-{n}", "item_name": name, "item_type": "Movie",
            "genres": rng.choice((None, ",".join(rng.sample(_GENRES, rng.randint(1, 4))))),
            "series_name": None, "series_id": None, "season_number": None, "episode_number": None,
        }

    def _show(self, rng: random.Random, n: int) -> dict:
        self._indexed(rng, f"show-{n}", "tv", f"Test Show {n}")
        return {
            "number": n, "genres": ",".join(rng.sample(_GENRES, rng.randint(1, 3))),
            "seasons": rng.randint(1, 5), "episodes": rng.randint(3, 12),
        }

    @staticmethod
    def episode(show: dict, season: int, number: int) -> dict:
        return {
            "item_id": f"show-{show['number']}-{season}-{number}", "item_name": f"Test Episode {number}",
            "item_type": "Episode", "genres": show["genres"],
            "series_name": f"Test Show {show['number']}",
            # Nobody found the series of the last one again.
            "series_id": f"show-{show['number']}" if show["number"] != 11 else None,
            "season_number": season, "episode_number": number,
        }

    def draw(self, rng: random.Random) -> dict:
        if rng.random() < 0.5:
            return rng.choice(self.movies)
        show = rng.choice(self.shows)
        episode = self.episode(show, rng.randint(1, show["seasons"]), rng.randint(1, show["episodes"]))
        if rng.random() < 0.1:  # an imported play can miss its numbers
            episode = {**episode, "season_number": None}
        return episode


def _evenings(rng: random.Random, titles: Titles, days: int, plays: int) -> Iterator[tuple[datetime, dict, int]]:
    """``(start, title, seconds)``: scattered plays, then evenings of several in a row."""
    left = plays
    while left > 0:
        day = FIRST_DAY + timedelta(days=rng.randrange(days))
        if rng.random() < 0.1:
            day = datetime(*rng.choice(_FESTIVE_DAYS), tzinfo=UTC)
        at = day + timedelta(minutes=rng.randrange(24 * 60), seconds=rng.randrange(60))
        run = rng.choice((1, 1, 1, 2, 3, 6, 11))
        show = rng.choice(titles.shows)
        in_order = rng.random() < 0.3
        for number in range(1, min(run, left) + 1):
            title = titles.episode(show, 1, number) if in_order else titles.draw(rng)
            seconds = rng.choice((0, 40, 120, 1500, 2700, 7200, 10800, 30000))
            yield at, title, seconds
            at += timedelta(seconds=seconds + rng.choice((-60, 0, 30, 290, 600)))
        left -= run


def _play_row(rng: random.Random, n: int, who: tuple[str, str], at: datetime, title: dict, seconds: int) -> dict:
    user_id, user_name = who
    is_video = title["item_type"] in ("Movie", "Episode")
    measured = rng.random() < 0.6
    # An old row with nothing stored falls back on its own estimate.
    stored = seconds if measured or rng.random() < 0.7 else 0
    ended = at + timedelta(seconds=seconds + rng.choice((0, 0, 0, 5400)))
    started = None if rng.random() < 0.01 else at
    open_ended, runtime = rng.random() < 0.02, rng.choice((0, 5400, 7200))
    watched = is_video and runtime and seconds >= 0.85 * runtime and stored >= 0.75 * runtime
    audio, subtitles = rng.choice(_AUDIO), rng.choice(_AUDIO)
    resolution, (library_name, library_id) = rng.choice(("4K", "1080p", None)), rng.choice(_LIBRARIES)
    return {
        **title, "session_key": f"play-{n}", "user_id": user_id, "user_name": user_name,
        "started_at": started, "last_seen_at": ended, "ended_at": None if open_ended else ended,
        "completed_at": at + timedelta(seconds=0.85 * runtime) if watched else None,
        "is_active": False, "measured": measured,
        "watched_seconds": stored, "exclusive_seconds": stored if is_video else 0,
        "watched_by_hour": spread_over_hours(at, stored) if is_video and stored else None,
        "duration_ticks": runtime * TICKS, "position_ticks": seconds * TICKS,
        "file_name": "Test Movie.mkv", "audio_language": audio, "subtitle_language": subtitles,
        "resolution": resolution, "library_name": library_name, "library_id": library_id,
    }


async def insert_rows(db, model, rows: list[dict]) -> None:
    """Straight to the table. A value given as ``None`` stays so: left out, a play without a
    start would take the moment of the run, and what it gives would change with the hour."""
    if rows:
        await db.execute(insert(model), rows, execution_options={"render_nulls": True})


async def put_on_shelf(db, titles: list[dict], library_id: str) -> None:
    """The titles of these plays, in a library since the first day."""
    await insert_rows(db, LibraryTitle, [
        {"library_id": library_id, "item_id": title["item_id"], "item_type": title["item_type"], "name": title["item_name"],
         "series_id": title["series_id"], "series_key": plain(title["series_name"]) or None,
         "season_number": title["season_number"], "episode_number": title["episode_number"],
         "released_at": FIRST_DAY, "arrived_at": FIRST_DAY, "missed_readings": 0}
        for title in {title["item_id"]: title for title in titles}.values()
    ])


async def make_history(db, seed: int, *, plays: int = 300, days: int = 420) -> dict[str, int]:
    """Four members and what they played. Returns their user ids by name."""
    rng = random.Random(seed)  # noqa: S311 -- a repeatable draw, nothing secret
    titles = Titles(rng)
    ids = {}
    for name, emby_id in PLAYERS.items():
        user, _ = await make_portal_user(db, username=name, emby_user_id=emby_id)
        ids[name] = user.id
    accounts = [(emby_id, name.upper() if name == "dave" else name) for name, emby_id in PLAYERS.items()]
    accounts += [(OLD_ALICE, "Alice"), ("emby-gone", "frank")]
    rows = []
    for who, share in zip(accounts, (1, 0.6, 0.3, 0.3, 0.1, 0.2), strict=True):
        for at, title, seconds in _evenings(rng, titles, days, int(plays * share)):
            rows.append(_play_row(rng, len(rows), who, at, title, seconds))
    rng.shuffle(rows)  # the table is in no order at all
    await insert_rows(db, PlaybackSession, rows)
    await insert_rows(db, EmbyTmdbIndex, titles.index)
    read_at = datetime.now(UTC)
    await insert_rows(db, LibraryCache, [
        {"lib_id": f"lib-{n}", "name": name, "collection_type": kind, "total_items": 9, "count_movies": 9,
         "listed_at": read_at, "updated_at": read_at, "complete_readings": SETTLED_READINGS, "quiet_readings": SETTLED_READINGS}
        for n, (name, kind) in enumerate((("Films", "movies"), ("Test Shows", "tvshows"), ("Archives", "unknown")))
    ])
    await put_on_shelf(db, titles.movies[:40], "lib-0")
    await put_on_shelf(db, titles.movies[40:], "lib-2")
    # Of the shows, what Alice has finished: she alone has seen whole all those of three episodes or more.
    await put_on_shelf(db, [
        row for row in rows if row["user_name"] == "alice" and row["completed_at"] and row["season_number"]
    ], "lib-1")
    await insert_rows(db, PlaybackPauseEvent, _pauses(rng, rows))
    await db.commit()
    return ids


def _pauses(rng: random.Random, rows: list[dict]) -> list[dict]:
    pauses = []
    for row in rng.sample(rows, len(rows) // 10):
        if row["started_at"] is None:
            continue
        at = row["started_at"] + timedelta(seconds=30)
        seconds = rng.choice((10, 119, 120, 200, 300, 301, None))
        pauses.append({
            **{field: row[field] for field in ("session_key", "user_id", "user_name", "item_id", "item_name", "item_type")},
            "pause_started_at": at, "duration_seconds": seconds,
            "resumed_at": at + timedelta(seconds=seconds) if seconds is not None else None,
        })
    return pauses
