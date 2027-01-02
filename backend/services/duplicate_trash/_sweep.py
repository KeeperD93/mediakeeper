"""What the daily task does of one trash: count a day, then tell which files have waited long enough."""
import logging
from pathlib import Path
from typing import NamedTuple

from ._cards import next_day, read_card, read_days, write_days
from ._gestures import drop_empty
from ._trash import (
    LEAVING,
    RETURNING,
    Kept,
    content_of,
    entries,
    id_of,
    is_back,
    kept_for,
)

logger = logging.getLogger("mediakeeper.duplicates")


class Due(NamedTuple):
    """An entry that has waited long enough, or whose deletion was cut short. ``kept``: the versions that must still
    stand for it, all of them or one at least (``every``), ``None`` when nothing of it is left but its card."""

    trash: Path
    entry_id: str
    kept: list[Kept] | None = None
    every: bool = True


def count_a_day(trash: Path, chosen: int | None, now: float) -> list[Due]:
    found, before = entries(trash), read_days(trash)
    days = {
        id_of(entry): next_day(before.get(id_of(entry)), chosen, now)
        for entry in found if not entry.name.endswith(RETURNING)
    }
    if days != before:
        try:
            write_days(trash, days)
        except OSError as exc:
            # The same count gives the same answer next time: no day counts twice.
            logger.warning("[DUPLICATES] Days not written in %r: %r", str(trash), exc)
    due = []
    for entry in found:
        counted = days.get(id_of(entry))
        try:
            due += _due(entry, counted is not None and counted.days >= counted.limit)
        except OSError as exc:
            logger.warning("[DUPLICATES] Unreadable in the trash: %r (%s)", str(entry), exc)
    return due


def _due(entry: Path, waited_enough: bool) -> list[Due]:
    if cut_short := entry.name.endswith(LEAVING):
        if not content_of(entry):
            return [Due(entry.parent, id_of(entry))]
        # Begun again from the start: the version kept that stood for it then may have gone since.
        entry = entry.rename(entry.with_name(id_of(entry)))
    card = read_card(entry)
    if card is None:  # nobody knows where it comes from: it only goes by hand
        return []
    if not content_of(entry) and is_back(entry, card):
        drop_empty(entry)
        return []
    if not (waited_enough or cut_short):
        return []
    return [Due(entry.parent, id_of(entry), kept_for(entry, card), card.every)]
