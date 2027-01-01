"""What the daily task does of one trash: count a day, then tell which files have waited long enough."""
import logging
from pathlib import Path
from typing import NamedTuple

from ._cards import DAYS, next_day, read_card, read_days, write_whole
from ._gestures import drop_empty
from ._trash import LEAVING, content_of, entries, id_of, is_back

logger = logging.getLogger("mediakeeper.duplicates")


class Due(NamedTuple):
    """An entry that has waited long enough. ``kept``: the versions that must still stand for it, all of them or one
    at least (``every``), ``None`` when its deletion was asked for and cut short."""

    trash: Path
    entry_id: str
    kept: list[str] | None = None
    every: bool = True


def count_a_day(trash: Path, limit: int, now: float) -> list[Due]:
    found, before = entries(trash), read_days(trash)
    days = {entry.name: next_day(before.get(entry.name), now) for entry in found if entry.name == id_of(entry)}
    if days != before:
        try:
            write_whole(trash / DAYS, days)
        except OSError as exc:
            # A full disk: the same count gives the same answer next time, no day counts twice.
            logger.warning("[DUPLICATES] Days not written in %r: %r", str(trash), exc)
    due = []
    for entry in found:
        try:
            due += _due(entry, days.get(entry.name, (0, now))[0] >= limit)
        except OSError as exc:
            logger.warning("[DUPLICATES] Unreadable in the trash: %r (%s)", str(entry), exc)
    return due


def _due(entry: Path, waited_enough: bool) -> list[Due]:
    if entry.name.endswith(LEAVING):
        return [Due(entry.parent, id_of(entry))]
    card = read_card(entry)
    if card is None:  # nobody knows where it comes from: it only goes by hand
        return []
    if not content_of(entry) and is_back(entry, card):
        drop_empty(entry)
        return []
    if not waited_enough:
        return []
    media_folder = entry.parent.parent
    return [Due(entry.parent, id_of(entry), [str(media_folder / path) for path in card.kept], card.every)]
