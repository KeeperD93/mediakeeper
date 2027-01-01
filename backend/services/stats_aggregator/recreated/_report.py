"""What the relink says of itself to whoever reads it: a line for each title, not one for each of its episodes."""
from collections import defaultdict
from collections.abc import Callable, Iterable

from services.stats_aggregator.recreated._played import Past
from services.title_evidence import plain

# The lines named to the interface. The counts always tell of all.
MOST_LINES = 50
_KINDS = {"Episode": "episode", "Movie": "movie"}


def lines_of(titles: Iterable[tuple[Past, str]], told: str, counted: Callable[[Past], set]) -> list[dict]:
    """``titles``, each with what is ``told`` of it: ``{"title", told, "kind", "count"}``. ``counted``: the episodes an
    id stands for."""
    lines: dict[tuple[str, str, str], dict] = {}
    episodes = defaultdict(set)
    for past, said in titles:
        kind = _KINDS.get(past.rows[0].item_type, "other")
        key = kind, plain(past.title), said
        lines.setdefault(key, {"title": past.title, told: said, "kind": kind})
        episodes[key] |= counted(past)
    return sorted(({**line, "count": len(episodes[key])} for key, line in lines.items()), key=lambda line: plain(line["title"]))


def episodes_played(past: Past) -> set:
    """An import can give one id to all the episodes of a series, and a series made again twice two ids to each."""
    return {past.item_id if None in number else number for number in past.numbers}


def count_of(lines: Iterable[dict]) -> int:
    """How many episodes and films."""
    return sum(line["count"] for line in lines)
