"""What the daily task does of one trash: count a day, then tell which files have waited long enough."""
import logging
from pathlib import Path
from typing import NamedTuple

from services.media_manager._io import _is_link, _name_taken

from ._cards import Card, next_day, read_card, read_days, write_days
from ._gestures import drop_empty
from ._trash import (
    CONTENT,
    LEAVING,
    RETURNING,
    Kept,
    content_of,
    entries,
    id_of,
    is_arriving,
    is_back,
    kept_for,
    size_of,
)

logger = logging.getLogger("mediakeeper.duplicates")


class Due(NamedTuple):
    """An entry that has waited long enough, or whose deletion was cut short. ``kept``: the versions that must still
    stand for it, all of them or one at least (``every``), ``None`` when none has to: somebody deleted it, or nothing of
    it is left but its card."""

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
            due += _due(entry, now, counted is not None and counted.days >= counted.limit)
        except OSError as exc:
            logger.warning("[DUPLICATES] Unreadable in the trash: %r (%s)", str(entry), exc)
    return due


def _due(entry: Path, now: float, waited_enough: bool) -> list[Due]:
    cut_short, inside = entry.name.endswith(LEAVING), content_of(entry)
    if cut_short and all(map(_holds_nothing, inside)):
        return [Due(entry.parent, id_of(entry))]
    card = read_card(entry)
    if card is None:  # nobody knows where it comes from: it only goes by hand
        return []
    if cut_short and _is_whole(entry, card):
        # Begun again from the start: the version kept that stood for it then may have gone since. What has lost a part
        # of it keeps its mark: it must neither pass for a film that waits, nor be given back.
        entry = entry.rename(entry.with_name(id_of(entry)))
    if not inside and is_back(entry, card):
        if not is_arriving(card, now):
            drop_empty(entry)
        return []
    if not (waited_enough or cut_short):
        return []
    return [Due(entry.parent, id_of(entry), None if card.agreed else kept_for(entry, card), card.every)]


def _holds_nothing(place: Path) -> bool:
    """Folders and nothing else. One that cannot be read raises: what it holds is not known."""
    return not _is_link(place) and place.is_dir() and all(map(_holds_nothing, place.iterdir()))


def _is_whole(entry: Path, card: Card) -> bool:
    main = entry / CONTENT / card.name
    return _name_taken(main) and size_of(main) >= card.size > 0
