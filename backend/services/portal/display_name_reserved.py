"""The names only the admin role may wear, and whether a name holds one of them or reads
like it. Pure text, no database."""
import re
import unicodedata

from services.portal.display_name_text import (
    display_name_skeleton,
    latin_reading,
    plain_letters,
)

# Only the admin role may wear these, or anything that reads like them.
RESERVED_DISPLAY_NAMES = frozenset({
    "admin", "administrator", "administrateur", "root",
})

_RESERVED_SKELETONS = frozenset(display_name_skeleton(n) for n in RESERVED_DISPLAY_NAMES)
_DIGITS = "0123456789"


def _spelled(word: str) -> str:
    """Pattern of ``word`` in plain letters cut into pieces by bars: a cut may fall
    anywhere, and the shapes ``display_name_skeleton`` makes one are the same letter."""
    shapes = {"m": r"(?:m|r\|?n)", "i": "[il1]", "o": "[o0]"}
    return r"\|?".join(shapes.get(letter, letter) for letter in word)


# « admin » opens every admin title and closes their compounds (sysadmin, SUPERADMIN):
# it is reserved where a piece starts or ends, not inside one (« Badminton »), where only
# « administr » is (« Superadministratrice »). « root » only between two cuts, so
# « Groot » and « Rootkit » stay free. One pattern, one scan: a name can read much longer
# than it is.
_RESERVED_RUN = re.compile("|".join((
    rf"\|{_spelled('admin')}", rf"{_spelled('admin')}\|",
    _spelled("administr"), rf"\|{_spelled('root')}\|",
)))
# Spaces narrower than the one between two words: six-per-em, punctuation, thin, hair,
# narrow no-break and mathematical.
_THIN_SPACES = str.maketrans("", "", "\u2006\u2008\u2009\u200a\u202f\u205f")


def _kind(ch: str) -> str:
    """Letter (marks included), digit, or neither."""
    category = unicodedata.category(ch)[0]
    return "L" if category in "LM" else "N" if category == "N" else ""


def words_of(name: str) -> list[str]:
    """Runs of letters, digits and marks."""
    words: list[str] = []
    current = ""
    for ch in name:
        if _kind(ch):
            current += ch
        elif current:
            words.append(current)
            current = ""
    return [*words, current] if current else words


def _pieces(word: str) -> list[str]:
    """A word cut where letters meet digits, where a small letter meets a capital
    (letters without case between them aside), and before the last capital of a
    run of capitals followed by a small letter (« ITAdmin »: « IT », « Admin »)."""
    pieces: list[str] = []
    current, kind, after_small = "", "", False
    for ch in word:
        if current and (_kind(ch) != kind or (ch.isupper() and after_small)):
            pieces.append(current)
            current, after_small = "", False
        elif ch.islower() and len(current) >= 2 and current[-1].isupper() and current[-2].isupper():
            pieces.append(current[:-1])
            current = current[-1]
        current += ch
        kind = _kind(ch)
        if ch.islower() or ch.isupper():
            after_small = ch.islower()
    return [*pieces, current] if current else pieces


def _holds_reserved(name: str) -> bool:
    # Digits only pad a word: dropped before 0 and 1 could read as o and i.
    if display_name_skeleton(name.strip(_DIGITS)) in _RESERVED_SKELETONS:
        return True
    for chunk in name.split():
        pieces = [plain_letters(piece) for word in words_of(chunk) for piece in _pieces(word)]
        if _RESERVED_RUN.search("|".join(["", *filter(None, pieces), ""])):
            return True
    return False


def is_reserved_display_name(name: str) -> bool:
    """A reserved name or a look-alike of one, alone or inside the name: any run of
    neighbouring pieces between two spaces, as a sign or an emoji does not part
    words (« Admin MediaKeeper », « ITAdmin », « Root1 », « AdMinistratrice »,
    « SUPERADMIN », « Bob Ad-min »), in Latin letters or in any drawn like them. A space
    too thin to be seen parts nothing either."""
    return any(
        _holds_reserved(text) or _holds_reserved(latin_reading(text))
        for text in {name, name.translate(_THIN_SPACES)}
    )
