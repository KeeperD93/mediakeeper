"""Whether what was played and a title of the library are the same work, once the id no longer
says so: two titles can bear one name, a remake and the one it replaced.

A runtime near the other proves little: the episodes of two short series often last the same,
give or take a few seconds. Their own titles do not coincide, and neither do, film by film, the
year in a file name or a runtime to the second.
"""
import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import reduce
from math import inf
from operator import or_

from constants.playback import TICKS_PER_SECOND

# How many runtimes must agree to the second, and how different from each other, when the titles
# say nothing: a whole series can hold to one length, and so can another.
SAME_FILES_SHARE = 0.8
SAME_FILES_RUNTIMES = 3
# When the name says nothing either: one more, or as many among so many episodes. And when nothing links the two
# names, two more again: every series of the libraries is compared, and two of one format can share a few by chance.
_SAME_FILES_RENAMED = 4
_EPISODES_ENOUGH = 6
_SAME_FILES_ANYWHERE = 6

# What stands for the title of an episode that has none, its digits left out.
_PLACEHOLDERS = frozenset({
    "", "e", "ep", "se", "episode", "episodio", "capitulo", "capitolo", "chapitre", "chapter", "folge", "teil",
    "aflevering", "deel", "odcinek", "avsnitt", "bolum", "partie", "part", "parte", "act", "acte",
    "pilot", "pilote", "piloto", "finale", "final", "tba", "tbd", "unknown", "inconnu",
    "第話", "第回", "第集", "話", "回", "集",
})
_YEAR = re.compile(r"(?<![0-9A-Za-z])(?:19|20)\d{2}(?![0-9A-Za-z])")


def plain(name: str | None) -> str:
    """A name without case, accents, spaces nor punctuation, in any alphabet."""
    decomposed = unicodedata.normalize("NFKD", (name or "").casefold())
    return "".join(char for char in decomposed if char.isalnum())


@dataclass(frozen=True)
class Clues:
    """What is known of one title: all that the history kept of an id, or the library of a file."""

    titles: frozenset[str] = frozenset()
    runtimes: frozenset[int] = frozenset()
    files: frozenset[str] = frozenset()

    @classmethod
    def of(
        cls, titles: Iterable[str | None] = (), runtimes: Iterable[int | None] = (), files: Iterable[str | None] = (),
    ) -> "Clues":
        return cls(*(frozenset(known for known in kind if known) for kind in (titles, runtimes, files)))

    @property
    def measured(self) -> set[int]:
        """The runtimes of a file: a whole number of seconds is what a catalogue says."""
        return {runtime for runtime in self.runtimes if runtime % TICKS_PER_SECOND}


def own_title(name: str | None) -> str | None:
    """The title as ``plain`` reads it, ``None`` when it is anybody's: « Episode 1 »."""
    title = plain(name)
    return title if re.sub(r"\d+", "", title) not in _PLACEHOLDERS else None


def _own_titles(clues: Clues) -> set[str]:
    return {title for name in clues.titles if (title := own_title(name))}


def same_title(past: Clues, now: Clues) -> bool | None:
    """``None`` when either side has no title of its own: « Episode 1 » is anybody's."""
    known, listed = _own_titles(past), _own_titles(now)
    return not known.isdisjoint(listed) if known and listed else None


def same_runtime(past: Clues, now: Clues, within: int = TICKS_PER_SECOND) -> bool:
    return any(abs(known - listed) <= within for known in past.runtimes for listed in now.runtimes)


def same_episode(past: Clues, now: Clues) -> bool:
    """Whether two episodes at one place, in series of one name, are one: by their own titles, or by
    their length when one has none."""
    titled = same_title(past, now)
    return same_runtime(past, now) if titled is None else titled


def _same_file(past: Clues, now: Clues) -> bool:
    """The name alone can be anybody's too: « S01E01.mkv »."""
    return not past.files.isdisjoint(now.files) and same_runtime(past, now)


def _same_files(episodes: Collection[tuple[Clues, Clues]]) -> bool:
    """The runtimes agree to the second, on lengths different enough not to be chance: the files
    of a folder renamed, whatever language their titles are now in."""
    timed = [(past, now) for past, now in episodes if past.runtimes and now.runtimes]
    agreed = [max(now.runtimes) for past, now in timed if same_runtime(past, now)]
    return _lengths(agreed) >= SAME_FILES_RUNTIMES and len(agreed) >= SAME_FILES_SHARE * len(timed)


def _lengths(runtimes: Iterable[int]) -> int:
    """How many of them are more than a second apart."""
    lengths, last = 0, -inf
    for runtime in sorted(runtimes):
        if runtime - last > TICKS_PER_SECOND:
            lengths, last = lengths + 1, runtime
    return lengths


def _agreed(episodes: Collection[tuple[Clues, Clues]]) -> list[Clues]:
    """Those listed that last what was played, to the tick. None, unless most of those that can be compared do."""
    timed = [(past, now) for past, now in episodes if past.measured and now.measured]
    agreed = [now for past, now in timed if past.measured & now.measured]
    return agreed if len(agreed) >= SAME_FILES_SHARE * len(timed) else []


def hold_same_files(episodes: Collection[tuple[Clues, Clues]]) -> bool:
    """Whether most of those that can be compared last what was played, to the tick, however few they are."""
    return bool(_agreed(episodes))


def could_be_same_files(episodes: Collection[tuple[Clues, Clues]]) -> bool:
    """Whether what is seen of a series, in part or before it was made again, can be the files played: enough to wait
    for it, never to give it the plays."""
    shared = {length for past, now in episodes for length in past.measured & now.measured}
    return hold_same_files(episodes) and len(shared) >= SAME_FILES_RUNTIMES


def are_same_files(episodes: Collection[tuple[Clues, Clues]], played: int, *, is_akin: bool) -> bool:
    """Whether what a series holds are the very files played, whatever it is called: the runtimes agree to the
    tick, for most of the episodes that can be compared. ``episodes``: those of the ``played`` it holds, half at least.
    ``is_akin``: the media server gives it as an answer to the name that was played."""
    agreed = _agreed(episodes)
    # One of them can have been played under several ids.
    akin = SAME_FILES_RUNTIMES if len(set(agreed)) >= _EPISODES_ENOUGH else _SAME_FILES_RENAMED
    return (
        _lengths(max(now.measured) for now in agreed) >= (akin if is_akin else _SAME_FILES_ANYWHERE)
        and 2 * len({now for _, now in episodes}) >= played
    )


@dataclass(frozen=True)
class SeriesProof:
    """What the episodes of a series say of it together, then of each of them."""

    # ``None`` when nothing tells.
    same: bool | None
    by_files: bool
    # Half of those that can be compared bear the same title of their own, or the same name of file.
    by_titles: bool = False
    # Two works can share their titles, a remake above all.
    by_titles_alone: bool = False
    # Found whatever its name: another series can have been played under it, with the same titles.
    to_the_tick: bool = False

    def covers(self, past: Clues, now: Clues) -> bool:
        """Whether an episode of the series is still the one listed there: the number of a
        special, above all, can be given to another."""
        if not self.same:
            return False
        is_file = not past.files.isdisjoint(now.files)
        if self.to_the_tick:
            # All of them: an episode of another series can have been given this id as well.
            return past.runtimes <= now.runtimes if past.runtimes else is_file
        return is_file or same_episode(past, now) or self.by_files and same_runtime(past, now)


def compare_series(episodes: Collection[tuple[Clues, Clues]]) -> SeriesProof:
    """Whether two series of one name are one, from the episodes that share a number: what was
    played, then what is listed.

    Half of those that can be compared is enough: episodes get replaced, renumbered and
    retitled, and one that differs must not lose the others.
    """
    files = [_same_file(past, now) for past, now in episodes]
    votes = [is_file or same_title(past, now) for is_file, (past, now) in zip(files, episodes, strict=True)]
    votes = [vote for vote in votes if vote is not None]
    by_files, by_titles = _same_files(episodes), bool(votes) and sum(votes) * 2 >= len(votes)
    if by_files or by_titles:
        return SeriesProof(True, by_files, by_titles, by_titles_alone=not by_files and sum(files) * 2 < len(votes))
    return SeriesProof(False if votes else None, by_files)


def same_film(past: Clues, now: Clues, year: int | None) -> bool:
    """Whether two films of one name are one: the year in the name of the file played, which a
    longer cut or a better copy keeps, or else the runtime to the second."""
    in_title = reduce(or_, (Counter(_YEAR.findall(title)) for title in past.titles | now.titles), Counter())
    named = {int(found) for file in past.files for found in Counter(_YEAR.findall(file)) - in_title}
    if year and named:
        if year in named:
            return True
        # Two countries do not always agree on the year.
        if all(abs(found - year) > 1 for found in named):
            return False
    return same_runtime(past, now)
