"""The name of a season folder taken apart, and the way seasons are written around it."""
import re
from collections import Counter
from collections.abc import Callable, Iterable
from typing import NamedTuple

from ._audio import mark_of, mark_with, without_release_words
from ._read import _SURE_RE, _find_season

# " - The House", "_Part two": a sign, then words without a number.
_OWN_RE = re.compile(r"(?:[ ._]*[-–:][ ._]*|[ ._]+)[^\W\d_]\D*")
_BRACKETS_RE = re.compile(r"\s*(?:\([^()]*\)|\[[^\[\]]*\])")
# "Season 1", "1. Staffel": words somebody chose, and not the "S01" of a release.
_CHOSEN_RE = re.compile(r"[^\W\d_]{4,} \d+|\d+\D{0,4}[^\W\d_]{4,}")
# "1st Season", "1ère saison": the next one is not "2st".
_RANK_RE = re.compile(r"\d+[^\W\d_]")


class SeasonName(NamedTuple):
    """"Season 1 - The House (MULTI)": "Season 1", " - The House", "(MULTI)"."""
    bare: str
    # What it is called after its number, and the mark of its language: never given to another season, never lost.
    own: str
    mark: str

    @property
    def shape(self) -> str:
        """How it is written, whatever its number and its language."""
        return re.sub(r"\d+", "0", self.bare) + ("()" if self.mark else "")

    @property
    def padding(self) -> str:
        """Whether a zero comes before the number; nothing from 10 on, where none tells."""
        number = re.search(r"\d+", self.bare)
        return "" if number is None or len(number[0].lstrip("0")) > 1 else "0" * len(number[0])

    @property
    def is_chosen(self) -> bool:
        return _CHOSEN_RE.fullmatch(self.bare) is not None

    def for_season(self, season: int) -> str:
        """Written alike for another one: "Season 1" gives "Season 12", and "S01" gives "S12"."""
        return re.sub(r"\d+", lambda number: f"{season:0{len(number[0])}d}", self.bare)


def read_season_name(name: str, *, as_model: bool = False) -> SeasonName | None:
    """``None`` for one that says something else, which must not be lost: "Season 1-3", "Season 1 (Uncut)", "Season 1 -
    12 episodes". ``as_model``: to write others alike, what it says between brackets left out."""
    mark = mark_of(name)
    text = mark_with(name, "")
    if as_model:
        text = _BRACKETS_RE.sub("", text)
    found = _find_season(text)
    if not found or found.start() or as_model and _RANK_RE.match(found[0]):
        return None
    after = text[found.end():]
    # "Season 1 1080p WEB": what a release adds goes, unless words come after it.
    sure = _SURE_RE.search(after)
    if sure and " - " in after[sure.end():]:
        return None
    own = (after[: sure.start()] if sure else after).rstrip(" ._-–[(")
    if own and not _OWN_RE.fullmatch(own):
        return None
    if sure and not without_release_words(own.strip(" ._-–:")):
        # "S01.MULTI.1080p": its language, which the mark of the folder says where the others bear one.
        own = ""
    # "S01.Part.Two.1080p": dots for spaces, as in a release.
    return SeasonName(found[0], re.sub(r"[._]+", " ", own) if own[:1] in {".", "_"} else own, mark)


def usual_name(names: Iterable[SeasonName], own: SeasonName | None = None) -> SeasonName | None:
    """One written as most of them are: the words first, then whether "1" is "01". Of two ways as frequent, that of
    ``own``, else the first met."""
    def most(names: list[SeasonName], way: Callable[[SeasonName], str]) -> list[SeasonName]:
        ways = Counter(filter(None, map(way, names)))
        usual = max(ways, key=lambda one: (ways[one], own is not None and one == way(own)), default=None)
        return [one for one in names if way(one) == usual] if usual else names

    found = most(most(list(names), lambda one: one.shape), lambda one: one.padding)
    return found[0] if found else None
