"""What the relink says of itself to whoever reads it: a line for each title, not one for each of its episodes."""
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable

from services.stats_aggregator.recreated._lookup import MOVIE, Number
from services.stats_aggregator.recreated._played import EPISODE, Past
from services.title_evidence import Clues, plain, same_runtime, same_title

# The lines named to the interface. The counts always tell of all.
MOST_LINES = 50
_KINDS = {EPISODE: "episode", MOVIE: "movie"}


def lines_of(titles: Iterable[tuple[Past, str]], told: str, counted: Callable[[Collection[Past]], int]) -> list[dict]:
    """``titles``, each with what is ``told`` of it: ``{"title", told, "kind", "count"}``. ``counted``: how many episodes
    or films the ids of a line stand for."""
    lines: dict[tuple[str, str, str], dict] = {}
    pasts = defaultdict(list)
    for past, said in titles:
        kind = _KINDS.get(past.rows[0].item_type, "other")
        key = kind, plain(past.title), said
        lines.setdefault(key, {"title": past.title, told: said, "kind": kind})
        pasts[key].append(past)
    return sorted(({**line, "count": counted(pasts[key])} for key, line in lines.items()), key=lambda line: plain(line["title"]))


def titles_played(pasts: Collection[Past]) -> int:
    """An import can give one id to all the episodes of a series, and a series made again twice two ids to each. Two
    series of one name hold another episode each at one place."""
    there: dict[Number | str, list[Clues]] = defaultdict(list)
    for past in pasts:
        for number, clues in past.clues_at.items():
            at = there[past.item_id if None in number else number]
            if not any(_may_be_one(clues, other) for other in at):
                at.append(clues)
    return sum(map(len, there.values()))


def _may_be_one(one: Clues, other: Clues) -> bool:
    titled = same_title(one, other)
    if titled is False:
        # In another language, its file is the same.
        return not one.measured.isdisjoint(other.measured)
    return bool(titled) or not (one.runtimes and other.runtimes) or same_runtime(one, other)


def count_of(lines: Iterable[dict]) -> int:
    """How many episodes and films."""
    return sum(line["count"] for line in lines)
