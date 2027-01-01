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
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, tzinfo
from enum import Enum, auto
from functools import cached_property
from operator import attrgetter

from services.instance_time import to_local
from services.watch_hours import hour_start

from ._others import Others
from ._play import (
    EPISODE,
    Break,
    DatedPlay,
    FinishedPlay,
    Play,
    Title,
    title_among,
    with_start,
)
from ._progress import Moments, Progress
from ._proofs import Proofs
from ._works import Inventory

type Month = tuple[int, int]
# A doubt that spares no date.
ALWAYS = datetime.min.replace(tzinfo=UTC)


def month_end(month: Month, zone: tzinfo) -> datetime:
    """The first moment after ``month`` on the clock of ``zone``."""
    year, number = month
    return datetime(year + number // 12, number % 12 + 1, 1, tzinfo=zone)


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
    # The libraries of films, of series or of both that hold something, or may, and that this player
    # can open: id -> normalised name.
    libraries: Mapping[str, str] = field(default_factory=dict)
    # The ids of every other one the media server has.
    other_libraries: Collection[str] = frozenset()
    # What these hold, title by title, as far as the rules can judge this player on it.
    inventory: Inventory = Inventory()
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
        return title_among(self.titles, play)

    def series_number(self, play: Play) -> int | None:
        """The TMDB number of the series of an episode."""
        title = self.title_of(play) if play.item_type == EPISODE else None
        return title.tmdb_id if title else None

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

    def unknown_titles(
        self, field: str, films_only: bool, on_day: Callable[[datetime], bool] | None = None,
    ) -> Iterator[FinishedPlay]:
        """The plays of the titles whose ``field`` is not known for certain, oldest first."""
        plays = self.finished if on_day is None else [play for play in with_start(self.finished) if on_day(play.local_start)]
        return (play for play in plays if not (films_only and play.item_type == EPISODE) and not self._knows(play, field))

    def unknown_title_at(
        self, field: str, films_only: bool, on_day: Callable[[datetime], bool] | None = None,
    ) -> datetime | None:
        """When a title was first watched whose ``field`` is not known for certain: what the rules on
        the titles now find in a later one, they may have found in that one, had it been ``on_day``."""
        return next((play.completed_at for play in self.unknown_titles(field, films_only, on_day)), None)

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
    def proofs(self) -> Proofs:
        """Which works of the inventory were watched to the end."""
        return Proofs(self.inventory, self.finished, self.titles)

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
    # The series they watched as the libraries hold them; and each library they may have seen whole,
    # on top of that.
    INVENTORY = auto()
    WHOLE_LIBRARIES = auto()
    COUNTERS = auto()
    PODIUMS = auto()
    PROFILE = auto()


@dataclass(frozen=True)
class Rule:
    # ``None`` when nothing says: whoever asks then leaves the trophy, and the progress shown, as they are.
    judge: Callable[[Player], Progress | None]
    needs: frozenset[Need] = frozenset({Need.PLAYS})
    # Reads what the player holds at its turn, with what the same check has just given.
    at_its_turn: bool = False
    # The field of ``Title`` it looks at: a title whose own is not known leaves a doubt.
    title_field: str | None = None
    # Leaves the episodes aside: a series nobody knows leaves no doubt.
    films_only: bool = False
    # The days it looks at: a title started on another one leaves no doubt either.
    on_day: Callable[[datetime], bool] | None = None
    # Reads the clock of the instance: ``zone_correction`` judges it again once a zone is chosen.
    by_the_clock: bool = False

    def read(self, player: Player) -> Progress | None:
        """The progress, without the dates that something lost, or never known, could move."""
        progress = self.judge(player)
        doubt = min(self._doubts(player), default=None)
        return progress if progress is None or doubt is None else progress.known_until(doubt)

    def _doubts(self, player: Player) -> Iterator[datetime]:
        yield from (moment for need, moment in player.doubts.items() if need in self.needs)
        # A play without a start may have come first, or last.
        if Need.PLAYS in self.needs and len(player.dated) < len(player.plays):
            yield ALWAYS
        if Need.OTHERS in self.needs and player.others.has_undated_plays:
            yield ALWAYS
        if self.title_field and (moment := player.unknown_title_at(self.title_field, self.films_only, self.on_day)):
            yield moment
