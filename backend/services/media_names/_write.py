"""Write the name a file should bear: a model filled in, then the changes asked of every name."""
import re
from collections.abc import Sequence
from enum import StrEnum
from typing import NamedTuple

from constants.media_names import NAME_WORDS
from services.media_manager import sanitize_filename

# What a disk takes for one name, in bytes.
_NAME_MAX_BYTES = 255
_EXPRESSION_MAX_CHARS = 120
# What an expression may cost on one name, each step doubling the work: a repeat is worth four, an option one.
_EXPRESSION_MAX_WORK = 12
_REPEAT_WORK = 4
_DEFAULT_LANGUAGE = "en-US"

_TOKEN_RE = re.compile(r"\{([a-z]+)\}")
# Left where a value was missing: what stands around it goes too.
_NOTHING = "\x00"
_AROUND_NOTHING_RE = re.compile(rf"[(\[]\s*{_NOTHING}\s*[)\]]|{_NOTHING}")
_LONELY_DASHES_RE = re.compile(r"(?:\s-)+(?=\s-\s)|^\s*-\s+|\s+-\s*$")
_WORD_START_RE = re.compile(r"(^|[\s\-'’(\[.])(\w)")
_EPISODE_NUMBERS_RE = re.compile(r"\bs\d+e\d+(?:-e\d+)*\b", re.IGNORECASE)
_INNER_GROUP_RE = re.compile(r"\((?:\?(?:[a-z]+:|:|[=!]|<[=!]|P<\w+>))?([^()]*)\)")
_LOOSE_REPEAT_RE = re.compile(r"[*+]|\{\d*,\d*\}")
# Not the sign that opens a group, nor the one that makes a repeat as short as can be.
_OPTION_RE = re.compile(r"(?<![(*+?}])\?")


class Case(StrEnum):
    """How the letters of every name are written."""
    AS_IS = "as_is"
    TITLE = "title"
    UPPER = "upper"
    LOWER = "lower"


class Values(NamedTuple):
    """What the words of a model stand for; what is not known leaves no trace in the name."""
    title: str
    year: int | None = None
    season: int | None = None
    episodes: tuple[int, int] | None = None
    name: str = ""
    quality: str = ""
    audio: str = ""
    date: str = ""


class Rule(NamedTuple):
    """A text to replace in every name, an expression when it says so."""
    find: str
    replace: str
    is_expression: bool = False
    is_on: bool = True


class Changes(NamedTuple):
    """What is asked of every name once its model is filled in, in this order."""
    find: str = ""
    replace: str = ""
    rules: Sequence[Rule] = ()
    spaces: bool = False
    case: Case = Case.AS_IS


def _episode_numbers(episodes: tuple[int, int], digits: int, is_crossed: bool) -> str:
    first, last = episodes
    if last == first:
        return f"{first:0{digits}d}"
    return f"{first:0{digits}d}-{'' if is_crossed else 'E'}{last:0{digits}d}"


def fill_model(model: str, values: Values, digits: int = 2) -> str:
    """The model with its words replaced; one that is not known stays as it was typed."""
    known = {
        "title": values.title,
        "year": str(values.year or ""),
        "season": "" if values.season is None else f"{values.season:02d}",
        # "01x01-02", where the other way is "S01E01-E02".
        "episode": _episode_numbers(values.episodes, digits, "x{episode}" in model) if values.episodes else "",
        "name": values.name, "quality": values.quality, "audio": values.audio, "date": values.date,
    }
    # In one pass: a title may hold the very word of a model.
    filled = _TOKEN_RE.sub(lambda match: (known[match[1]] or _NOTHING) if match[1] in known else match[0], model)
    if _NOTHING in filled:
        filled = _LONELY_DASHES_RE.sub("", _AROUND_NOTHING_RE.sub("", filled))
    return " ".join(filled.split())


def season_folder_name(number: int, language: str) -> str:
    """The name of the folder of a season, in the language titles are looked up in: "Season 01"."""
    words = NAME_WORDS.get(language, NAME_WORDS[_DEFAULT_LANGUAGE])
    return f"{words.season} {number:02d}"


def is_safe_expression(expression: str) -> bool:
    """Whether an expression can be read, and cannot keep the server busy for ever on a name.

    What does is a repeat, an option or a choice inside a repeated group, or too many of them in a row.
    """
    if not 0 < len(expression) <= _EXPRESSION_MAX_CHARS:
        return False
    try:
        re.compile(expression)
    except re.error:
        return False
    # What is escaped or between brackets is a letter like another.
    plain = re.sub(r"\\.", "a", expression)
    plain = re.sub(r"\[\^?\]?[^\]]*\]", "a", plain)
    work = _REPEAT_WORK * len(_LOOSE_REPEAT_RE.findall(plain)) + len(_OPTION_RE.findall(plain))
    while group := _INNER_GROUP_RE.search(plain):
        is_loose = bool(re.search(r"[*+{|?]", group[1]))
        if is_loose and re.match(r"[*+{]", plain[group.end():]):
            return False
        work += group[1].count("|").bit_length()
        # Kept as an option: the group around this one is as loose as it is.
        plain = plain[: group.start()] + ("a?" if is_loose else "a") + plain[group.end():]
    return work <= _EXPRESSION_MAX_WORK


def _replaced(name: str, rule: Rule) -> str:
    if not rule.is_expression:
        return name.replace(rule.find, rule.replace) if rule.find else name
    if not is_safe_expression(rule.find):
        return name
    try:
        return re.sub(rule.find, rule.replace, name, flags=re.IGNORECASE)
    except (re.error, IndexError):  # a group the replacement names and the expression has not
        return name


def _in_case(name: str, case: Case) -> str:
    match case:
        case Case.UPPER:
            return name.upper()
        case Case.LOWER:
            return name.lower()
        case Case.TITLE:
            titled = _WORD_START_RE.sub(lambda match: match[1] + match[2].upper(), name.lower())
            return _EPISODE_NUMBERS_RE.sub(lambda match: match[0].upper(), titled)
        case _:
            return name


def _cut_to_fit(name: str, extension: str) -> str:
    room = _NAME_MAX_BYTES - len(extension.encode())
    if len(name.encode()) <= room:
        return name
    short = name.encode()[:room].decode(errors="ignore")
    return (short.rsplit(" ", 1)[0] if " " in short else short).rstrip(" -")


def write_name(name: str, extension: str, changes: Changes) -> str | None:
    """The whole name of the file, or ``None`` when nothing is left of it."""
    if changes.find:
        name = name.replace(changes.find, changes.replace)
    for rule in changes.rules:
        if rule.is_on:
            # No disk takes a longer name, and each letter more costs an expression dearly.
            name = _replaced(name[:_NAME_MAX_BYTES], rule)
    if changes.spaces:
        name = re.sub(r"[._]+", " ", name)
    name = sanitize_filename(_in_case(name, changes.case))
    if not name.strip(". "):
        return None
    return _cut_to_fit(name, extension) + extension
