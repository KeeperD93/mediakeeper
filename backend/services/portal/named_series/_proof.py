"""Whether the episodes played under one name are those of a series of TMDB, by their own titles.

A trophy given stays given, and two series can share a name, or a version from another country most of the titles of the
first: in doubt, a play is of no series.
"""
from collections import defaultdict
from collections.abc import Collection, Hashable, Iterable, Mapping, Sequence
from enum import Enum, auto
from fractions import Fraction
from functools import cached_property
from typing import NamedTuple

from ._said import Said, anybodys, said_by

LEAST_EPISODES = 3
# Of the episodes whose titles compare. With half of them, the version of another country passes for the first.
AGREEING_SHARE = Fraction(2, 3)

type Place = tuple[int, int]


class PlayedEpisode(NamedTuple):
    """A play, by anybody and to the end or not."""

    play_id: int
    # The member, and the series when an import names it by an id: each of them has to bring a proof of their own.
    witness: Hashable
    item_id: str
    title: str
    # ``None`` for a special, or without a number.
    place: Place | None
    # In ticks, how long it was played.
    played: int = 0
    # An import says no more, not even whether that was to its end.
    without_length: bool = False
    # In ticks as well, how long its file lasts, when the media server said it.
    length: int = 0


class Group:
    """Every play of the episodes of one name: each is a proof, those ``without_series`` are what a series is looked for."""

    def __init__(self, name: str, plays: Sequence[PlayedEpisode], without_series: Collection[int]) -> None:
        self.name, self.plays, self.without_series = name, plays, frozenset(without_series)
        self.said = {title: said_by(title, name) for title in {play.title for play in plays}}
        self._anybodys = anybodys((play.place, self.said[play.title]) for play in plays)

    def tells(self, play: PlayedEpisode) -> bool:
        said = self.said[play.title]
        return said.tells and said.words not in self._anybodys

    @property
    def seasons(self) -> list[int]:
        return sorted({play.place[0] for play in self.plays if play.place})

    @property
    def by_witness(self) -> Collection[list[PlayedEpisode]]:
        plays = defaultdict(list)
        for play in self.plays:
            plays[play.witness].append(play)
        return plays.values()


class Says(Enum):
    """What the title of a play says of a series."""

    CONFIRMS = auto()
    DENIES = auto()
    # TMDB has this title at another place, or as another part: the library numbered them otherwise.
    ELSEWHERE = auto()
    # Not among the episodes TMDB lists.
    BEYOND = auto()
    NOTHING = auto()


class Candidate:
    """A series of TMDB, and what each play says of it. ``listed``: its titles in the seasons played, by language."""

    def __init__(self, group: Group, listed: Iterable[Mapping[Place, str | None]]) -> None:
        self._group = group
        self._places: set[Place] = set()
        self._told: dict[Place, set[Said]] = defaultdict(set)
        self._words: set[str] = set()
        for titles in listed:
            self._places |= titles.keys()
            said = {place: said_by(title, group.name) for place, title in titles.items()}
            silent = anybodys(said.items())
            for place, one in said.items():
                if one.tells and one.words not in silent:
                    self._told[place].add(one)
                    self._words.add(one.words)
        self.says = {play.play_id: self._judge(play) for play in group.plays}
        # A file seen before its title came is told by who saw it since.
        elsewhere = {(play.item_id, play.place) for play in group.plays if self.says[play.play_id] is Says.ELSEWHERE}
        self._told_by_others = {
            play.play_id for play in group.plays if self.says[play.play_id] is Says.NOTHING and (play.item_id, play.place) in elsewhere
        }
        self.says |= dict.fromkeys(self._told_by_others, Says.ELSEWHERE)

    def _judge(self, play: PlayedEpisode) -> Says:
        if play.place is None:
            return Says.NOTHING
        if play.place not in self._places:
            return Says.BEYOND
        said, told, tells = self._group.said[play.title], self._told.get(play.place, ()), self._group.tells(play)
        if said in told:
            return Says.CONFIRMS if tells else Says.NOTHING
        if said.words in self._words:
            return Says.ELSEWHERE
        return Says.DENIES if tells and told else Says.NOTHING

    @cached_property
    def confirmed(self) -> set[int]:
        return {play_id for play_id, says in self.says.items() if says is Says.CONFIRMS}

    @cached_property
    def denied(self) -> set[int]:
        return {play_id for play_id, says in self.says.items() if says in (Says.DENIES, Says.ELSEWHERE)}

    @property
    def is_proved(self) -> bool:
        return self._is_proved_by(self._group.plays, LEAST_EPISODES)

    def _is_proved_by(self, plays: Collection[PlayedEpisode], least: int) -> bool:
        confirmed = {play.place for play in plays if self.says[play.play_id] is Says.CONFIRMS}
        compared = confirmed | {play.place for play in plays if self.says[play.play_id] is Says.DENIES}
        return len(confirmed) >= least and len(confirmed) >= AGREEING_SHARE * len(compared)

    def is_unsure_of(self, season: int) -> bool:
        """Whether a title of this season may be known in another language."""
        return any(
            play.place and play.place[0] == season and self.says[play.play_id] in (Says.DENIES, Says.NOTHING) for play in self._group.plays
        )

    def yields_to(self, other: "Candidate") -> bool:
        """Two that explain the same episodes: one stays when some titles speak for it against the other, and none the
        other way round."""
        return not self.confirmed.isdisjoint(other.confirmed) and not (
            self.confirmed & other.denied and other.confirmed.isdisjoint(self.denied)
        )

    def plays_among(self, others: Iterable["Candidate"]) -> set[int]:
        """Those that are of this series, never one that TMDB has at another place. Of a witness who saw another series
        of the name as well, only those whose title confirms this one."""
        elsewhere = set[int]().union(*(other.confirmed for other in others)) - self.confirmed
        found = set()
        for plays in self._group.by_witness:
            if self._is_proved_by(plays, 1):
                kept = set(Says) - {Says.ELSEWHERE}
                if any(play.play_id in elsewhere for play in plays):
                    kept = {Says.CONFIRMS}
                elif self._has_two_at_a_place(plays) or self._goes_on_with_another(plays):
                    # One more than TMDB lists may be of either: the list is then longer, and nobody finishes too early.
                    kept = {Says.CONFIRMS, Says.BEYOND}
                found |= {play.play_id for play in plays if self.says[play.play_id] in kept}
        return found

    def _goes_on_with_another(self, plays: Iterable[PlayedEpisode]) -> bool:
        """In the middle of a season, several titles that differ and that all come after those that agree: another series of
        the name, taken up where this one was left. Those that a source writes otherwise are scattered, or of whole seasons."""
        at: dict[Says, set[Place]] = defaultdict(set)
        for play in plays:
            if play.place:
                at[self.says[play.play_id]].add(play.place)
        last, differ = max(at[Says.CONFIRMS]), at[Says.DENIES] - at[Says.CONFIRMS]
        return len(differ) > 1 and last < min(differ) and last[0] == min(differ)[0]

    def _has_two_at_a_place(self, plays: Iterable[PlayedEpisode]) -> bool:
        """A title that confirms the series, and next to it another file or a title that does not."""
        at: dict[Place | None, dict[Says, set[str]]] = defaultdict(lambda: defaultdict(set))
        for play in plays:
            at[play.place][Says.NOTHING if play.play_id in self._told_by_others else self.says[play.play_id]].add(play.item_id)
        return any(
            says[Says.CONFIRMS] and (says[Says.DENIES] or says[Says.NOTHING] - says[Says.CONFIRMS]) for says in at.values()
        )


def plays_of(candidates: Mapping[int, Candidate]) -> dict[int, set[int]]:
    """The plays of each of them that is proved, by TMDB number, whether they have a series or not."""
    proved = {number: one for number, one in candidates.items() if one.is_proved}
    found = {}
    for number, one in proved.items():
        if not any(one.yields_to(other) for other in proved.values() if other is not one):
            found[number] = one.plays_among(other for other in candidates.values() if other is not one)
    return found
