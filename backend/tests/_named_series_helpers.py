"""A TMDB of a few series, and what was watched under their names, to look for a series by its name."""
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

import pytest

from constants.full_recalc import RECALC_AWAITED_KEY
from constants.libraries import SETTLED_READINGS
from constants.playback import TICKS_PER_SECOND
from models.playback_stats import LibraryCache, PlaybackSession
from services.portal.emby_index import _outlines
from services.portal.named_series import Group, PlayedEpisode, _pass
from services.settings import set_setting
from services.title_evidence import plain
from services.watchlist_scanner import TmdbSilent
from tests._trophy_inventory_helpers import held_episode, shelve

NOW = datetime.now(UTC)
# What TMDB writes for a title nobody gave it, by language.
UNTITLED = {
    "fr": "Épisode {}", "en": "Episode {}", "de": "Folge {}", "ru": "Эпизод {}", "da": "Afsnit {}", "cs": "{}. epizoda",
    "fi": "Jakso {}", "ko": "에피소드 {}", "ja": "第{}話",
}

SEA = ("The Harbour", "The Lighthouse", "Low Tide", "The Storm", "Driftwood", "The Island", "Salt", "The Wreck", "The Crossing", "Homecoming")
WOOD = ("The Clearing", "Oak and Ash", "The Trap", "Foxfire", "The Sawmill", "Deep Roots", "First Snow", "The Stag", "Embers", "The Path Out")

type Title = str | None | dict[str, str]


class FakeTmdb:
    """A name or a title can be one per language. Nothing is asked with a connection held."""

    def __init__(self) -> None:
        self.series: dict[int, dict] = {}
        self.asked: list[tuple[str, str, str | None]] = []
        self.is_silent: Callable[[str, str | None], bool] = lambda path, query: False

    def add(self, tmdb_id: int, name: Title, *seasons: Sequence[Title], original_name: str | None = None, minutes: int = 45, **fields) -> None:
        """``seasons``: the titles of each, from the first one on. ``fields``: what the search says of it."""
        self.series[tmdb_id] = {
            "name": name, "original_name": original_name or (name if isinstance(name, str) else ""), "status": "Ended",
            "seasons": [[{"title": title, "minutes": minutes} for title in titles] for titles in seasons],
            "original_language": "ja", "first_air_date": "1974-01-01", "genre_ids": [18], **fields,
        }

    async def ask(self, path: str, language: str = "fr-FR", **params: str) -> dict:
        self.asked.append((path, language, params.get("query")))
        if self.is_silent(path, params.get("query")):
            raise TmdbSilent
        if path == "/search/tv":
            return {"results": [
                {"id": number, **one, "name": _in(one["name"], language)} for number, one in self.series.items()
                if plain(params["query"]) in f"{plain(_in(one['name'], language))} {plain(one['original_name'])}"
            ]}
        number, _, season = path.removeprefix("/tv/").partition("/season/")
        series = self.series.get(int(number))
        if not series or season and int(season) > len(series["seasons"]):
            return {}
        if not season:
            return {"status": series["status"], "seasons": [{"season_number": 0, "episode_count": 2}, *(
                {"season_number": n, "episode_count": len(titles)} for n, titles in enumerate(series["seasons"], 1)
            )]}
        return {"episodes": [
            {
                "episode_number": n, "name": _in(episode["title"], language, n), "runtime": episode["minutes"],
                "air_date": (NOW - timedelta(days=3000 - n)).date().isoformat(),
            } for n, episode in enumerate(series["seasons"][int(season) - 1], 1)
        ]}

    async def ask_for(self, db, path: str, language: str = "fr-FR", *, strict: bool, patient: bool, **params: str) -> dict:
        """In the place of ``ask_tmdb``."""
        assert strict and patient and not db.in_transaction()
        return await self.ask(path, language, **params)

    @property
    def questions(self) -> Counter[str]:
        return Counter("search" if query else "season" if "/season/" in path else "series" for path, _, query in self.asked)


@pytest.fixture
def tmdb_of_series(monkeypatch) -> FakeTmdb:
    """What answers about the series, for the time of a test."""
    tmdb = FakeTmdb()
    monkeypatch.setattr("services.tmdb._cached_key", "key")
    monkeypatch.setattr(_pass, "ask_tmdb", tmdb.ask_for)
    monkeypatch.setattr(_pass, "_unanswered", set())
    monkeypatch.setattr(_outlines, "ask_tmdb", tmdb.ask_for)
    return tmdb


@pytest.fixture
async def a_recalculation_awaited(db_session, tmdb_of_series) -> None:
    """In front of a library known for long, that holds another series."""
    db_session.add(LibraryCache(
        lib_id="shows", name="Shows", collection_type="tvshows", listed_at=NOW, updated_at=NOW,
        complete_readings=SETTLED_READINGS, quiet_readings=SETTLED_READINGS,
    ))
    await shelve(db_session, held_episode(1, series="On The Shelf", tmdb_id=99))
    await set_setting(db_session, RECALC_AWAITED_KEY, NOW.isoformat())


def _in(text: Title, language: str, number: int = 0) -> str:
    if isinstance(text, str):
        return text
    code = language[:2]
    return (text or {}).get(code) or UNTITLED.get(code, "Episode {}").format(number)


class Watched(NamedTuple):
    """An episode played to its end."""

    who: str
    place: tuple[int | None, int | None]
    title: str
    item_id: str
    started_at: datetime
    name: str = "Test Series"
    # Under the id of its series.
    imported: bool = False


def watch(
    who: str, titles: Iterable[str], *, name: str = "Test Series", season: int = 1, first: int = 1, days_ago: int = 300, item_id: str | None = None,
) -> list[Watched]:
    """One after the other within a day, from the episode ``first`` on. ``item_id``: that of the series, for a history
    imported."""
    day = NOW - timedelta(days=days_ago)
    return [
        Watched(who, (season, n), title, item_id or f"{days_ago}-{season}-{n}", day + timedelta(minutes=50 * n), name, item_id is not None)
        for n, title in enumerate(titles, first)
    ]


def as_group(watched: Sequence[Watched], with_series: Iterable[int] = ()) -> Group:
    """The plays numbered from 0, in their order. ``with_series``: those that have one already."""
    plays = [
        PlayedEpisode(n, (play.who, play.item_id if play.imported else None), play.item_id, play.title, play.place if all(play.place) else None)
        for n, play in enumerate(watched)
    ]
    return Group(watched[0].name, plays, set(range(len(plays))).difference(with_series))


def as_sessions(watched: Iterable[Watched], **fields) -> list[PlaybackSession]:
    """As the history keeps them: those imported only say how long they were played."""
    def session(play: Watched) -> PlaybackSession:
        ended_at = play.started_at + timedelta(minutes=45)
        key = f"{play.who}-{plain(play.name)}-{play.item_id}-{play.place}-{play.started_at:%m%d%H%M}"
        return PlaybackSession(**{
            "session_key": f"js_{key}" if play.imported else key, "user_id": f"emby-{play.who}", "user_name": play.who, "item_id": play.item_id,
            "item_name": play.title, "item_type": "Episode", "series_name": play.name, "season_number": play.place[0], "episode_number": play.place[1],
            "started_at": play.started_at, "last_seen_at": ended_at, "ended_at": ended_at, "completed_at": None if play.imported else ended_at,
            "duration_ticks": 0 if play.imported else 45 * 60 * TICKS_PER_SECOND, "watched_seconds": 45 * 60, "exclusive_seconds": 45 * 60, "is_active": False,
            **fields,
        })
    return [session(play) for play in watched]
