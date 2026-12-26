"""What the rules read of one play, and of the title it was of."""
from collections.abc import Collection, Hashable, Iterable, Mapping
from datetime import datetime, timedelta
from functools import lru_cache
from types import MappingProxyType
from typing import Generic, NamedTuple, TypeVar

from sqlalchemy import Row

from constants.playback import (
    IMPORTED_BY_SERIES_PREFIX,
    IMPORTED_SESSION_KEY_PREFIXES,
    RESUME_WINDOW,
    SILENCE_LIMIT,
    TICKS_PER_SECOND,
)
from services.title_evidence import plain

# When a play started, and when its title counted as watched: not always known. Written the long
# way, as a covariant one has to be.
Start = TypeVar("Start", bound=datetime | None, default=datetime | None, covariant=True)
Finish = TypeVar("Finish", bound=datetime | None, default=datetime | None, covariant=True)

MOVIE = "Movie"
EPISODE = "Episode"
# Asked again for each play, by each rule.
plain_name = lru_cache(maxsize=4096)(plain)
# Two films seldom last the same to the second, the episodes of two series often do: a file is told by its own length.
_SAME_EPISODE = TICKS_PER_SECOND // 100
# Begun since, and not closed: longer ago, nothing will close it, and it counts for what it is.
_STILL_PLAYING = timedelta(days=1)
# How long before ``now`` a play that was open then may bear its end, with the time the collector takes to see it.
_MAY_BE_OPEN = max(SILENCE_LIMIT, RESUME_WINDOW) + timedelta(minutes=1)


def may_be_open(ended_at: datetime | None, now: datetime) -> bool:
    """Whether it may have been open ``now``. A play is closed on the last moment it really played, long before when it
    was paused, and one just closed can go on."""
    return ended_at is None or ended_at > now - _MAY_BE_OPEN


def is_playing(started_at: datetime | None, ended_at: datetime | None, now: datetime) -> bool:
    """Whether it went on ``now``, that may be over since."""
    return may_be_open(ended_at, now) and started_at is not None and started_at > now - _STILL_PLAYING


def length_unknown(play: "Play | Row") -> bool:
    """An imported play only says how long it went on: until the length of its title comes, it may have
    reached the end."""
    return not play.runtime_ticks and play.session_key.startswith(IMPORTED_SESSION_KEY_PREFIXES)


def _bears_its_series(play: "Play | Row") -> bool:
    return play.item_type == EPISODE and play.session_key.startswith(IMPORTED_BY_SERIES_PREFIX)


def _index_id(play: "Play | Row") -> str | None:
    """Where the library index files the title: under its own id, or that of its series."""
    if play.item_type != EPISODE:
        return play.item_id
    return play.series_id or (play.item_id if _bears_its_series(play) else None)


class Play(NamedTuple, Generic[Start, Finish]):
    """One play, under the names of its table. Moments are in UTC, ``local_start`` aside."""

    session_key: str
    # The media server account: two plays of one at the same moment fill a day once.
    user_id: str
    item_id: str
    item_type: str
    item_name: str
    series_name: str | None
    # ``None`` until the periodic library pass finds it, on the plays recorded before it was kept.
    series_id: str | None
    season_number: int | None
    episode_number: int | None
    library_name: str | None
    library_id: str | None
    genres: str | None
    audio_language: str | None
    subtitle_language: str | None
    resolution: str | None
    # ``None`` on a play never dated, or never closed.
    started_at: Start
    ended_at: datetime | None
    # Set on the play that brought its title to the end: a title counted as watched. An imported
    # play is judged on its played time, once the length of its title is known (``_rows``).
    completed_at: Finish
    watched_seconds: int
    watched_by_hour: Mapping[str, int] | None
    # The seconds that count as this player's watching, measured or estimated.
    counted_seconds: int
    measured: bool
    # How long an imported title lasts, once the media server has said so.
    runtime_ticks: int | None
    # How long any title lasts, imported or not.
    length_ticks: int | None
    # ``None`` on the plays recorded before it was kept: their languages are those of the first tracks
    # of the file, heard or not.
    file_name: str | None
    # Of those: whether the file held no other language, once the media server has said so.
    language_certain: bool | None
    # The start on the clock of the instance.
    local_start: Start

    @property
    def imported(self) -> bool:
        """From another statistics tool: only its played time is known."""
        return self.session_key.startswith(IMPORTED_SESSION_KEY_PREFIXES)

    @property
    def heard(self) -> str | None:
        """The language it was heard in, when that is certain."""
        return self.audio_language if self.file_name or self.language_certain else None

    @property
    def title_key(self) -> Hashable:
        """The same for two plays of one title for certain: some imported episodes only bear the id of
        their series. ``Player.apart`` tells two titles from each other."""
        if self.bears_its_series:
            return self.item_id, self.season_number, self.episode_number, self.item_name
        return self.item_id

    @property
    def place(self) -> Hashable | None:
        """An episode by its place in its series, ``None`` when nobody numbered it."""
        if self.series_name is None or self.season_number is None or self.episode_number is None:
            return None
        return self.series_name, self.season_number, self.episode_number

    @property
    def title_in_series(self) -> Hashable:
        """An episode by its title, cut as the imports cut it: « Series - s01e01 - Title »."""
        return self.series_name, plain_name(self.item_name.rpartition(" - ")[2])

    @property
    def bears_its_series(self) -> bool:
        """An episode imported under the id of its series."""
        return _bears_its_series(self)

    @property
    def index_id(self) -> str | None:
        return _index_id(self)


type DatedPlay = Play[datetime]
type FinishedPlay = Play[datetime | None, datetime]


class Title(NamedTuple):
    """What the library index knows of a film or a series, or knew when it was removed."""

    production_year: int | None
    # ``None`` until TMDB has answered: it can be the one of another title.
    original_language: str | None
    date_created: datetime | None
    # The TMDB collection of a film, ``None`` as well while TMDB has not been asked.
    collection_id: int | None
    removed: bool
    name: str | None = None
    is_series: bool = False
    # Whether TMDB has answered.
    asked: bool = True
    tmdb_id: int | None = None
    # The TMDB genres, by number; ``None`` until it has answered about them.
    genre_ids: Collection[int] | None = None
    # Whether TMDB files a film under Christmas, ``None`` until then as well.
    christmas: bool | None = None
    # How long the film now lasts, or each episode of the series, by item id.
    lengths: Mapping[str, int | None] = MappingProxyType({})


def same_name(known: str | None, played: str | None) -> bool:
    """Case, accents and punctuation aside. A title that has no name bears nobody's, and one made of signs
    alone only its own."""
    return bool(known) and (known == played or plain_name(known) == plain_name(played) != "")


def _same_length(one: int | None, other: int | None, within: int = TICKS_PER_SECOND) -> bool:
    return bool(one and other and abs(one - other) <= within)


def same_film(one: Play, other: Play) -> bool:
    """Whether two plays under one id are of one film, as ``title_among`` tells a title."""
    return same_name(one.item_name, other.item_name) or _same_length(one.length_ticks, other.length_ticks)


def title_among(titles: Mapping[str, Title], play: Play | Row) -> Title | None:
    """What is known of the film played, or of the series of the episode, gone since or not.

    A media server installed again gives its ids to other titles: one only answers for the plays that
    bear its name or, renamed since or read in another language, that last what it lasts, to the second."""
    index_id = _index_id(play)
    title = titles.get(index_id) if index_id else None
    if title is None or title.is_series != (play.item_type == EPISODE):
        return None
    named = same_name(title.name, play.series_name if title.is_series else play.item_name)
    within = _SAME_EPISODE if title.is_series else TICKS_PER_SECOND
    return title if named or _same_length(title.lengths.get(play.item_id), play.length_ticks, within) else None


def with_start[F: (datetime, datetime | None)](plays: Iterable[Play[datetime | None, F]]) -> list[Play[datetime, F]]:
    """The plays that have a start, in the same order."""
    dated: list = [play for play in plays if play.started_at is not None]
    return dated


class Break(NamedTuple):
    """A pause that ended."""

    item_id: str
    paused_at: datetime
    resumed_at: datetime
    seconds: int | None
