"""Everything a trophy rule may read of one player, free of the database.

A rule takes a :class:`Player` and answers a :class:`Progress`: nothing awaited, nothing
written. The same rule serves the check that follows a play and a whole recalculation.
"""
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import (
    Callable,
    Collection,
    Hashable,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, tzinfo
from enum import Enum, auto
from functools import cached_property, lru_cache
from operator import attrgetter
from typing import Generic, NamedTuple, TypeVar

from sqlalchemy import Row

from constants.playback import (
    IMPORTED_BY_SERIES_PREFIX,
    IMPORTED_SESSION_KEY_PREFIXES,
)
from services.instance_time import to_local
from services.title_evidence import plain
from services.watch_hours import hour_start

from ._others import Others
from ._progress import Moments, Progress

type Month = tuple[int, int]
# When a play started, and when its title counted as watched: not always known. Written the long
# way, as a covariant one has to be.
Start = TypeVar("Start", bound=datetime | None, default=datetime | None, covariant=True)
Finish = TypeVar("Finish", bound=datetime | None, default=datetime | None, covariant=True)

MOVIE = "Movie"
EPISODE = "Episode"
# Asked again for each play of a title that left the library.
_plain = lru_cache(maxsize=4096)(plain)
# A doubt that spares no date.
ALWAYS = datetime.min.replace(tzinfo=UTC)


def month_end(month: Month, zone: tzinfo) -> datetime:
    """The first moment after ``month`` on the clock of ``zone``."""
    year, number = month
    return datetime(year + number // 12, number % 12 + 1, 1, tzinfo=zone)


def length_unknown(play: "Play | Row") -> bool:
    """An imported play only says how long it went on: until the length of its title comes, it may have
    reached the end."""
    return not play.runtime_ticks and play.session_key.startswith(IMPORTED_SESSION_KEY_PREFIXES)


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
    # play is judged on its played time, once the length of its title is known (``_load``).
    completed_at: Finish
    watched_seconds: int
    watched_by_hour: Mapping[str, int] | None
    # The seconds that count as this player's watching, measured or estimated.
    counted_seconds: int
    measured: bool
    # How long an imported title lasts, once the media server has said so.
    runtime_ticks: int | None
    # ``None`` on the plays recorded before it was kept: their languages are those of the first tracks
    # of the file, heard or not.
    file_name: str | None
    # The start on the clock of the instance.
    local_start: Start

    @property
    def imported(self) -> bool:
        """From another statistics tool: only its played time is known."""
        return self.session_key.startswith(IMPORTED_SESSION_KEY_PREFIXES)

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
        return self.series_name, _plain(self.item_name.rpartition(" - ")[2])

    @property
    def bears_its_series(self) -> bool:
        """An episode imported under the id of its series."""
        return self.item_type == EPISODE and self.session_key.startswith(IMPORTED_BY_SERIES_PREFIX)

    @property
    def index_id(self) -> str | None:
        """Where the library index files the title: under its own id, or that of its series."""
        if self.item_type != EPISODE:
            return self.item_id
        return self.series_id or (self.item_id if self.bears_its_series else None)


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


@dataclass(frozen=True)
class Player:
    """One player at one moment. Only what the rules asked for need is filled in."""

    now: datetime
    zone: tzinfo
    # Oldest first, the undated ones last, without the titles the admin left out.
    plays: Sequence[Play] = ()
    # By item id: the titles played, and the series of the episodes.
    titles: Mapping[str, Title] = field(default_factory=dict)
    paused_days: Collection[date] = frozenset()
    breaks: Sequence[Break] = ()
    others: Others = Others()
    # The libraries of films, of series or of both that hold something: id -> normalised name.
    libraries: Mapping[str, str] = field(default_factory=dict)
    # Rule key -> one moment per thing done outside of watching.
    counters: Mapping[str, Moments] = field(default_factory=dict)
    # The rank in each finished month at least two players took part in, oldest first; ``None`` in
    # one this player did not.
    podiums: Sequence[tuple[Month, int | None]] = ()
    joined_at: datetime | None = None
    has_picture: bool = False
    wears_title: bool = False
    level: int = 0
    xp: int = 0
    # ``(moment, xp)`` of every gain, oldest first. They date a level when they add up to ``xp``.
    xp_gains: Sequence[tuple[datetime, int]] = ()
    # Trophies held, with the date of each, and those the last ones ask for (``achievements_required``).
    held: Mapping[str, datetime | None] = field(default_factory=dict)
    required: Collection[str] = frozenset()
    # From ``_doubts``: the moment each thing read stops being all that counted in its time.
    doubts: "Mapping[Need, datetime]" = field(default_factory=dict)

    def on_clock(self, moment: datetime) -> datetime:
        """``moment`` on the clock of the instance."""
        return to_local(moment, self.zone) or moment

    def title_of(self, play: Play) -> Title | None:
        """What is known of the film played, or of the series of the episode, gone since or not.

        A media server installed again gives its ids to other titles: one that is gone only
        answers for the plays that bear its name."""
        title = self.titles.get(play.index_id) if play.index_id else None
        if title is None or title.is_series != (play.item_type == EPISODE):
            return None
        if title.removed and _plain(title.name) != _plain(play.series_name if title.is_series else play.item_name):
            return None
        return title

    def apart(self, play: Play) -> Hashable:
        """What only differs between two titles for certain, to count different ones: watched here and
        imported as well, an episode bears two ids. Its place in the series says it is one, or its title
        when the import has no number."""
        if play.place is None and play.bears_its_series and (same := self._titled.get(play.title_in_series)):
            # Seasons share titles, « Episode 1 »: the one played the closest in time.
            moment = play.started_at or ALWAYS
            after = bisect_left(same, moment, key=attrgetter("started_at"))
            play = min(same[max(after - 1, 0):after + 1], key=lambda other: abs(other.started_at - moment))
        return self._numbered.get(play.place, play.title_key)

    @cached_property
    def _numbered(self) -> dict[Hashable, Hashable]:
        """The title at each place, under its own id rather than one an import made up."""
        titles: dict[Hashable, Hashable] = {}
        for play in sorted(self.plays, key=attrgetter("bears_its_series")):
            if play.place:
                titles.setdefault(play.place, play.title_key)
        return titles

    @cached_property
    def _titled(self) -> dict[Hashable, list[DatedPlay]]:
        """The episodes known by a number or an id of their own, by title, oldest first."""
        titles: dict[Hashable, list[DatedPlay]] = defaultdict(list)
        for play in self.dated:
            if play.item_type == EPISODE and (play.place or not play.bears_its_series):
                titles[play.title_in_series].append(play)
        return titles

    def unknown_title_at(self, field: str, films_only: bool) -> datetime | None:
        """When a title was first watched whose ``field`` is not known for certain: what the rules on
        the titles now find in a later one, they may have found in that one."""
        return next((
            play.completed_at for play in self.finished
            if not (films_only and play.item_type == EPISODE) and not self._knows(play, field)
        ), None)

    def _knows(self, play: Play, field: str) -> bool:
        """Whether what the index says of ``field``, nothing included, is said of that title."""
        title = self.title_of(play)
        if title is None:
            return False
        if field == "collection_id":
            return title.asked  # most films are part of none
        value = getattr(title, field)
        # Played before it was added: the server recreated the title since, and its first date is lost.
        return value is not None and (field != "date_created" or play.started_at is None or value <= play.started_at)

    @cached_property
    def dated(self) -> list[DatedPlay]:
        return with_start(self.plays)

    @cached_property
    def days(self) -> dict[date, list[DatedPlay]]:
        """The dated plays by the local day they started on."""
        days: dict[date, list[DatedPlay]] = defaultdict(list)
        for play in self.dated:
            days[play.local_start.date()].append(play)
        return days

    @cached_property
    def watched_on(self) -> dict[date, list[tuple[int, Play]]]:
        """The seconds each film or episode was watched for on each local day, hour by hour: in a zone
        off by half an hour, the half past midnight stays with the day before."""
        days: dict[date, list[tuple[int, Play]]] = defaultdict(list)
        day_of: dict[str, date] = {}
        for play in self.plays:
            seconds: Counter[date] = Counter()
            for hour, watched in (play.watched_by_hour or {}).items():
                if hour not in day_of:
                    day_of[hour] = self.on_clock(hour_start(hour)).date()
                seconds[day_of[hour]] += watched
            for day, watched in seconds.items():
                days[day].append((watched, play))
        return days

    @cached_property
    def finished(self) -> list[FinishedPlay]:
        """The titles counted as watched, by the play that reached the end of each, oldest first."""
        finished: list = [play for play in self.plays if play.completed_at]
        return sorted(finished, key=attrgetter("completed_at"))

    @cached_property
    def finished_on(self) -> dict[date, list[Play[datetime, datetime]]]:
        """The titles counted as watched, by the local day their last play started on."""
        days: dict[date, list[Play[datetime, datetime]]] = defaultdict(list)
        for play in with_start(self.finished):
            days[play.local_start.date()].append(play)
        return days


class Need(Enum):
    """What the loader must fill in for a rule to answer."""

    PLAYS = auto()
    TITLES = auto()
    # When everybody else watched; what they did, and how much of it, on top of that.
    OTHERS = auto()
    THEIR_TITLES = auto()
    PAUSED_DAYS = auto()
    BREAKS = auto()
    LIBRARIES = auto()
    COUNTERS = auto()
    PODIUMS = auto()
    PROFILE = auto()


@dataclass(frozen=True)
class Rule:
    judge: Callable[[Player], Progress]
    needs: frozenset[Need] = frozenset({Need.PLAYS})
    # Reads what the player holds at its turn, with what the same check has just given.
    at_its_turn: bool = False
    # The field of ``Title`` it looks at: a title whose own is not known leaves a doubt.
    title_field: str | None = None
    # Leaves the episodes aside: a series nobody knows leaves no doubt.
    films_only: bool = False
    # Reads the clock of the instance: ``zone_correction`` judges it again once a zone is chosen.
    by_the_clock: bool = False

    def read(self, player: Player) -> Progress:
        """The progress, without the dates that something lost, or never known, could move."""
        progress = self.judge(player)
        doubt = min(self._doubts(player), default=None)
        return progress if doubt is None else progress.known_until(doubt)

    def _doubts(self, player: Player) -> Iterator[datetime]:
        yield from (moment for need, moment in player.doubts.items() if need in self.needs)
        # A play without a start may have come first, or last.
        if Need.PLAYS in self.needs and len(player.dated) < len(player.plays):
            yield ALWAYS
        if Need.OTHERS in self.needs and player.others.has_undated_plays:
            yield ALWAYS
        if self.title_field and (moment := player.unknown_title_at(self.title_field, self.films_only)):
            yield moment
