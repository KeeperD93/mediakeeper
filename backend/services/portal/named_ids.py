"""The id of a series found again by its name (``named_series``): nothing kept the one the media server gave it.

It stands in ``playback_sessions.series_id`` and in ``removed_titles`` where that one would. The media server knows
nothing of it, and is never asked.
"""
from hashlib import sha256
from typing import overload

from sqlalchemy import ColumnElement

from services.title_evidence import plain

_PREFIX = "tmdb:"
# As much as ``removed_titles.emby_item_id`` holds.
_MAX_LENGTH = 64
_DIGEST_LENGTH = 12


def named_id(tmdb_id: int, name: str) -> str:
    """By the name it was played under as well: a series can have had two, and a title only answers for its own."""
    named = f"{_PREFIX}{tmdb_id}:{plain(name)}"
    if len(named) <= _MAX_LENGTH:
        return named
    # Two long names of one series often start the same.
    return named[:_MAX_LENGTH - _DIGEST_LENGTH] + sha256(named.encode()).hexdigest()[:_DIGEST_LENGTH]


@overload
def is_named(series_id: str) -> bool: ...
@overload
def is_named(series_id: ColumnElement[str]) -> ColumnElement[bool]: ...
def is_named(series_id: str | ColumnElement[str]) -> bool | ColumnElement[bool]:
    return series_id.startswith(_PREFIX)
