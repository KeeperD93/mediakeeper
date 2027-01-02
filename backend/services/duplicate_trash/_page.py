"""The trash as the Duplicates page shows it, and what is asked of it there."""
from collections.abc import Awaitable, Callable
from functools import partial
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from constants import duplicate_errors as errs
from constants.duplicate_trash import DELETED, RESTORED
from core.database import release_connection
from services.media_manager import get_categories
from services.media_manager._claims import claim, in_use

from ._cards import is_replaced
from ._disks import ask
from ._folders import ANSWER_TIMEOUT_S, ask_each, still_there, trash_in
from ._gestures import Done, aim_of, erase, forget, give_back
from ._history import remember
from ._settings import chosen_days
from ._trash import entries, id_of, media_folders, read_trash


async def list_trash(db: AsyncSession) -> dict:
    """What waits in the trash of each media folder that answers, the last one put there first. ``silent``: the
    media folders that do not answer, their trash with them."""
    days = await chosen_days(db)
    labels = {category.get("path"): category.get("label") for category in await get_categories(db)}
    await release_connection(db)
    answers = await ask_each(media_folders(), _read)
    found: dict[str, dict] = {}
    for folder, listed in answers.items():
        for entry in listed or ():
            # A disk and the pool it belongs to show the same one.
            found.setdefault(entry["id"], {**entry, "media_folder": folder})
    there, all_answered = await still_there((version for entry in found.values() for version in entry["kept"]), answers)
    return {
        "items": [
            {
                **{key: value for key, value in entry.items() if key not in ("limit", "kept", "every", "agreed")},
                "left": max(0, (days or entry["limit"]) - entry["counted"]),
                "replaced": entry["agreed"] or is_replaced(entry["kept"], entry["every"], there)
                # A disk says nothing: the daily task, which waits longer, may find them on it.
                or (None if entry["kept"] and not all_answered else False),
            }
            for entry in sorted(found.values(), key=lambda entry: entry["at"], reverse=True)
        ],
        "silent": [
            {"name": labels.get(folder) or Path(folder).name, "media_folder": folder}
            for folder, listed in answers.items() if listed is None
        ],
    }


def _read(folder: str) -> list[dict]:
    trash = trash_in(folder)
    return read_trash(trash) if trash else []


def _held(folder: str) -> list[Path]:
    trash = trash_in(folder)
    return entries(trash) if trash else []


async def restore_from_trash(db: AsyncSession, entry_ids: list[str]) -> list[dict]:
    return await _one_by_one(db, entry_ids, _restore, RESTORED)


async def delete_from_trash(db: AsyncSession, entry_ids: list[str]) -> list[dict]:
    return await _one_by_one(db, entry_ids, partial(_on_entry, partial(erase, by_hand=True)), DELETED)


async def forget_in_trash(db: AsyncSession, entry_ids: list[str]) -> list[dict]:
    """Take off the list files that left by another way: nothing is deleted, the history has nothing to say."""
    return await _one_by_one(db, entry_ids, partial(_on_entry, forget))


async def _one_by_one(
    db: AsyncSession, entry_ids: list[str], gesture: Callable[[str, Path], Awaitable[Done | str]], action: str | None = None,
) -> list[dict]:
    """One result for each, in the order asked: ``success`` with the name of the file, or an ``error`` code."""
    answers = await ask_each(media_folders(), _held)
    places = {id_of(entry): (folder, entry) for folder, held in answers.items() for entry in held or ()}
    missing = errs.NO_ANSWER if None in answers.values() else errs.ALREADY_DONE
    results = []
    for entry_id in entry_ids:
        outcome = await gesture(*places[entry_id]) if entry_id in places else missing
        if isinstance(outcome, str):
            results.append({"error": outcome})
            continue
        if action:
            await remember(db, action, outcome)
        results.append({"success": True, "name": outcome.name})
    return results


async def _restore(folder: str, entry: Path) -> Done | str:
    """The media manager neither moves nor deletes the folder a file goes back to meanwhile."""
    try:
        aim = await ask(folder, aim_of, entry, seconds=ANSWER_TIMEOUT_S)
    except OSError:  # a ``TimeoutError`` is one
        return errs.RESTORE_FAILED
    places = [entry.with_name(id_of(entry)), *([aim] if aim else [])]
    if in_use(*places):
        return errs.ITEM_BUSY
    with claim(*places):
        return await ask(folder, give_back, entry.parent, id_of(entry), seconds=None)


async def _on_entry(work: Callable[[Path, str], Done | str], folder: str, entry: Path) -> Done | str:
    place = entry.with_name(id_of(entry))
    if in_use(place):
        return errs.ITEM_BUSY
    with claim(place):
        return await ask(folder, work, entry.parent, id_of(entry), seconds=None)
