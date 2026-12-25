"""Searching and sorting names whatever the alphabet they are written in.

The database is made with ``--locale=C``: its ``lower()`` only knows the letters A to Z, and it sorts
"zebra" before "Élite". The collation is therefore named in the query, which spares touching an
existing database.
"""
import re
import unicodedata
from collections.abc import Callable
from typing import Any

from sqlalchemy import ColumnElement, String, func, literal
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import FunctionElement

# The rules of Unicode, tied to no language. Every PostgreSQL built with ICU has it, ours included.
_COLLATION = '"und-x-icu"'


class _Lowered(FunctionElement):
    """Lower case, for the letters of every alphabet."""

    type = String()
    inherit_cache = True


class _Alphabetical(FunctionElement):
    """The place of a name in a sorted list: neither its case nor its accents send it apart."""

    type = String()
    inherit_cache = True


@compiles(_Lowered)
@compiles(_Alphabetical)
def _on_sqlite(element, compiler, **kw) -> str:
    return f"lower({compiler.process(element.clauses, **kw)})"


@compiles(_Lowered, "postgresql")
def _lowered(element, compiler, **kw) -> str:
    # The sigma that ends a word is a letter of its own: "ΟΔΥΣ" would not be found in "ΟΔΥΣΣΕΙΑ".
    return f"replace(lower({compiler.process(element.clauses, **kw)} COLLATE {_COLLATION}), 'ς', 'σ')"


@compiles(_Alphabetical, "postgresql")
def _alphabetical(element, compiler, **kw) -> str:
    return f"({compiler.process(element.clauses, **kw)} COLLATE {_COLLATION})"


def lowered(text: str) -> str:
    """``text`` as the database compares it."""
    return text.lower().replace("ς", "σ")


def folded(text: str) -> str:
    """``text`` without its accents nor its case, to find it as people type it or to sort it, where the
    database is not asked."""
    plain = unicodedata.normalize("NFKD", text).casefold()
    return "".join(ch for ch in plain if not unicodedata.combining(ch))


def _lower_for(text: str) -> Callable[..., ColumnElement[Any]]:
    """The letters A to Z are only found in themselves: the plain ``lower()`` does, three times faster."""
    return func.lower if text.isascii() else _Lowered


def holds(column: ColumnElement[str], text: str) -> ColumnElement[bool]:
    """Whether ``column`` holds ``text``, ignoring case. ``%`` and ``_`` are looked for as they are."""
    lower = _lower_for(text)
    searched = re.sub(r"([/%_])", r"/\1", text)
    return lower(column).like(lower(literal(f"%{searched}%")), escape="/")


def same_text(column: ColumnElement[str], text: str) -> ColumnElement[bool]:
    """Whether ``column`` is ``text``, ignoring case."""
    lower = _lower_for(text)
    return lower(column) == lower(literal(text))


def alphabetical(column: ColumnElement[str]) -> ColumnElement[str]:
    """What to sort by for ``column`` to come in alphabetical order."""
    return _Alphabetical(column)
