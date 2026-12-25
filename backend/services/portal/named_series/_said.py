"""What the title of an episode says, once taken out all that any series can have: a number, its place, the name of
its series. « Part Two » says nothing."""
import re
import unicodedata
from collections import defaultdict
from collections.abc import Hashable, Iterable
from typing import NamedTuple

from constants.title_words import NUMBER_WORDS, SMALL_WORDS
from services.title_evidence import own_title

_PLACE_IN_NAME = re.compile(r"s\d+e\d+|\d+x\d+")
# « 2nd », « 3e », « 1re »: the number alone matters.
_ORDINAL = re.compile(r"(\d+)(?:st|nd|rd|th|e|er|re|ere|eme|nde?|o|a|te?r?)?")
_DIGITS_OR_LETTERS = re.compile(r"\d+|\D+")


class Said(NamedTuple):
    words: str
    # That of a part above all: « The Island (1) » is not « The Island ».
    numbers: tuple[int, ...]

    @property
    def tells(self) -> bool:
        return own_title(self.words) is not None


def said_by(title: str | None, series: str) -> Said:
    """What the title of an episode of ``series`` says."""
    name, words, numbers = set(_words(series)), [], []
    for word in _words(title):
        if word.isdecimal():
            numbers.append(int(word))
        elif number := NUMBER_WORDS.get(word):
            numbers.append(number)
        elif word not in name and word not in SMALL_WORDS:
            words.append(word)
    return Said("".join(words), tuple(numbers))


def _words(text: str | None) -> list[str]:
    """In any alphabet, without accents, each number apart from the letters next to it."""
    kept = []
    for char in unicodedata.normalize("NFKD", (text or "").casefold()):
        if not char.isdecimal() and (number := unicodedata.numeric(char, 0)):  # In ideograms, « 第五話 ».
            kept.append(f" {number:.0f} ")
        elif char.isalnum():
            kept.append(char)
        elif not unicodedata.combining(char):
            kept.append(" ")
    found = []
    for word in "".join(kept).split():
        if ordinal := _ORDINAL.fullmatch(word):
            found.append(ordinal[1])
        elif not _PLACE_IN_NAME.fullmatch(word):
            found += _DIGITS_OR_LETTERS.findall(word)
    return found


def anybodys(titles: Iterable[tuple[Hashable, Said]]) -> set[str]:
    """The words that several of these ``(place, title)`` bear with another number, « Auditions 2 », or that are at more
    than two places: an episode numbered anew has two. « Эпизод 5 » is one of them, in a language no list knows."""
    numbers, places = defaultdict(set), defaultdict(set)
    for place, said in titles:
        numbers[said.words].add(said.numbers)
        places[said.words].add(place)
    return {words for words in places if len(numbers[words]) > 1 or len(places[words]) > 2}
