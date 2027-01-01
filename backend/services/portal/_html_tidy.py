"""What the HTML filter agrees to read, checked before its parser does.

A mark left open at the end of a block is opened again by the parser, attributes included, in
every block that follows: the text comes out far longer than it went in. The editor closes each
tag in its turn and puts no block inside a mark: what it writes does not grow.
"""
import re
from typing import Final

from constants.portal_content import CONTENT_UNREADABLE
from core.errors import CodedError

# Not enough to grow by much, whatever its tags: a short text may be written by hand.
_LOOSE_MAX_CHARS: Final[int] = 1_000
# Each tag is looked up among those open around it.
_MAX_DEPTH: Final[int] = 100

_VOID = frozenset({"br", "col", "hr", "img"})
_INLINE = frozenset({
    "a", "abbr", "b", "br", "code", "em", "i", "img", "mark", "s", "small", "span", "strong",
    "sub", "sup", "u",
})

# A whole tag, its values quoted and its attributes few, or a « < » that opens none. What the end
# of the text cuts short is neither. Nothing read more loosely than by the parser, which would let
# a tag look closed that is not: its own spaces alone, no letter that folds into another.
_SPACE = r"[ \t\n\f\r]"
_ATTRIBUTE = rf"""{_SPACE}++[^\s"'<>/=]++(?:=(?:"[^"]*+"|'[^']*+'))?"""
_TAG = re.compile(
    rf"<(?:(/?)([a-z][a-z0-9]*+)(?:{_ATTRIBUTE}){{0,20}}+{_SPACE}*+/?>|(?![^<>]*+\Z))",
    re.IGNORECASE | re.ASCII,
)

# Dropped with all they hold before the parser reads, even written in a value: a text with one of
# them is not the text the parser gets.
DROPPED_BLOCK: Final[str] = r"<(script|style)\b"
_DROPPED_BLOCK = re.compile(DROPPED_BLOCK, re.IGNORECASE)


class HtmlRefused(CodedError, ValueError):
    """A text the filter does not read; ``code`` is safe to send to the client."""


def _is_tidy(raw: str) -> bool:
    """Every tag closed in its turn, no block inside a mark: what the editor writes."""
    opened: list[str] = []
    for tag in _TAG.finditer(raw):
        closing, name = tag[1], (tag[2] or "").lower()
        if closing:
            if not opened or opened.pop() != name:
                return False
            continue
        in_a_mark = bool(opened) and opened[-1] in _INLINE
        if not name or (in_a_mark and name not in _INLINE):
            return False
        if name not in _VOID:
            opened.append(name)
            if len(opened) > _MAX_DEPTH:
                return False
    return True


def check_readable(raw: str) -> None:
    """Raises ``HtmlRefused`` for a long text that no editor writes, and that could grow."""
    if len(raw) > _LOOSE_MAX_CHARS and (_DROPPED_BLOCK.search(raw) or not _is_tidy(raw)):
        raise HtmlRefused(CONTENT_UNREADABLE)
