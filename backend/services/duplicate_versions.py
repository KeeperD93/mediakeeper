"""Which files listed under one title hold the same programme.

The media server groups files by title, and may put another episode, a double
episode, the second half or a longer cut there. Two files are only copies of each
other when nothing says otherwise: the episodes and the parts in their names, then
their length.
"""
import re
from typing import NamedTuple

# Two lengths of one programme may differ by a few minutes: credits, or the
# speed-up of a PAL release (4 %).
DURATION_SLACK = 0.05
DURATION_SLACK_S = 120

BY_EPISODES = "episodes"
BY_PARTS = "parts"
BY_DURATION = "duration"
BY_IDENTITY = "identity"

# S01E01, S01E01-E02, S01E01E02, S01E01-S01E02, S01E01-02, but not S01E01-720p.
_SEASON_EPISODE_RE = re.compile(
    r"s(?P<season>\d{1,4})[ ._-]{0,3}e(?P<first>\d{1,4})"
    r"(?P<more>(?:[ ._-]{0,3}(?:s\d{1,4}[ ._-]?)?e\d{1,4}|-\d{1,3}(?![a-z0-9]))*)",
    re.IGNORECASE,
)
# 1x01, 1x01-1x02, 1x01-02, but not 1920x1080 nor the codec of "DDP5.1x264".
_CROSS_RE = re.compile(
    r"(?<!\d)(?P<season>\d{1,2})x(?!26[456])(?P<first>\d{2,3})(?!\d)"
    r"(?P<more>(?:-(?:\d{1,2}x)?\d{2,3}(?![a-z0-9]))*)",
    re.IGNORECASE,
)
# Ep 01, Episode 01, Épisode 01, E01, E01a, without a season, but not "Wall-E 2008" nor E5.1.
_EPISODE_RE = re.compile(
    r"(?<![a-z0-9])(?:[eé]p(?:isode)?[ ._-]?|e(?=\d{2,3}(?!\d)))(?P<first>\d{1,4})"
    r"(?P<more>(?:-e?\d{1,3}(?![a-z0-9]))*)[a-d]?(?![a-z0-9])",
    re.IGNORECASE,
)
# CD1, Disc 2, Part 1, Partie 2, Pt.1, then S01E01a, 1x01b, E01a: always after such a
# word or an episode, a bare number belongs to the title. Not the sound of "PT.5.1".
_PART_RE = re.compile(
    r"(?<![a-z0-9])(?:cd|dis[ck]|disque|part(?:i?e)?|pt)[ ._-]{0,3}(?P<number>\d{1,2})(?![a-z0-9]|\.\d(?!\d))"
    r"|(?<![a-z0-9])(?:s\d{1,4}[ ._-]{0,3}e|\d{1,2}x|e(?:p(?:isode)?[ ._-]?)?)\d{1,4}(?P<letter>[a-d])(?![a-z0-9])",
    re.IGNORECASE,
)
_LAST_NUMBER_RE = re.compile(r"(\d+)(?!.*\d)")


class Episodes(NamedTuple):
    season: int | None
    first: int
    last: int

    def __str__(self) -> str:
        season = "" if self.season is None else f"S{self.season:02d}"
        last = "" if self.last == self.first else f"-E{self.last:02d}"
        return f"{season}E{self.first:02d}{last}"


def read_episodes(name: str) -> Episodes | None:
    """The episodes a file name announces, ``None`` when it says nothing."""
    for pattern in (_SEASON_EPISODE_RE, _CROSS_RE, _EPISODE_RE):
        match = pattern.search(name)
        if match:
            season = match.groupdict().get("season")
            first = int(match["first"])
            more = _LAST_NUMBER_RE.search(match["more"])
            last = max(first, int(more[1])) if more else first
            return Episodes(None if season is None else int(season), first, last)
    return None


def read_parts(name: str) -> tuple[int, ...]:
    """The parts a file name announces ("Part 2 CD1": 2, 1), none for a whole programme."""
    return tuple(
        int(match["number"]) if match["number"] else ord(match["letter"].lower()) - ord("a") + 1
        for match in _PART_RE.finditer(name)
    )


def _same_episodes(a: Episodes | None, b: Episodes | None) -> bool:
    if a is None or b is None:
        return True
    return (a.first, a.last) == (b.first, b.last) and (None in (a.season, b.season) or a.season == b.season)


def _same_duration(a: int, b: int) -> bool:
    return not a or not b or abs(a - b) <= max(DURATION_SLACK_S, DURATION_SLACK * max(a, b))


def why_not_copies(a: dict, b: dict) -> str | None:
    """What tells two sources apart, ``None`` when nothing does."""
    if not _same_episodes(_episodes_of(a), _episodes_of(b)):
        return BY_EPISODES
    lengths_known = a.get("duration_s") and b.get("duration_s")
    parts_a, parts_b = read_parts(a["name"]), read_parts(b["name"])
    # Named by one alone, a part may be in the title of the episode: their lengths tell.
    if parts_a != parts_b and (parts_a and parts_b or not lengths_known):
        return BY_PARTS
    if not _same_duration(a.get("duration_s") or 0, b.get("duration_s") or 0):
        return BY_DURATION
    # Grouped by a bare name: only their lengths can say it is one film.
    if a.get("loose_id") != b.get("loose_id") and not lengths_known:
        return BY_IDENTITY
    return None


def _episodes_of(source: dict) -> Episodes | None:
    listed = source.get("listed_episodes")
    return read_episodes(source["name"]) or (Episodes(*listed) if listed else None)


def sort_versions(sources: list[dict]) -> tuple[list[dict], str | None]:
    """Number the sources by programme (``version``), with what tells them apart.

    A source that says too little to choose between two programmes is one of its own."""
    versions: list[list[dict]] = []
    numbers: dict[int, int] = {}
    # The most telling first: the others then join the one programme they fit.
    order = sorted(
        range(len(sources)),
        key=lambda i: (
            (_episodes_of(sources[i]) is None) + (not read_parts(sources[i]["name"])) + (not sources[i].get("duration_s"))
        ),
    )
    for i in order:
        fitting = [n for n, held in enumerate(versions) if all(why_not_copies(sources[i], s) is None for s in held)]
        numbers[i] = fitting[0] if len(fitting) == 1 else len(versions)
        if numbers[i] == len(versions):
            versions.append([])
        versions[numbers[i]].append(sources[i])
    reasons = {
        why_not_copies(a, b) for n, held in enumerate(versions) for other in versions[n + 1:] for a in held for b in other
    }
    told_by = next((reason for reason in (BY_EPISODES, BY_PARTS, BY_DURATION, BY_IDENTITY) if reason in reasons), None)
    numbered = [
        {
            **{key: value for key, value in source.items() if key not in ("listed_episodes", "loose_id")},
            "version": numbers[i],
            "episodes": str(_episodes_of(source) or ""),
        }
        for i, source in enumerate(sources)
    ]
    return numbered, told_by
