"""Files put in the trash as the Duplicates page puts them, without the page."""
from __future__ import annotations

import errno
import json
import os
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

from services import media_manager
from services.duplicate_trash import _gestures, _sweep, _task, _trash, empty_trash
from services.duplicate_whole import weight_of
from services.media_manager import categories
from services.media_manager.move import _sync_delete_unless

# Written out: under another name, the trashes already on the disks would be forgotten.
TRASH = ".mediakeeper-trash"
URL = "/api/duplicates/trash"
A_DAY = 86_400
START = 1_800_000_000.0
ENTRY_RE = re.compile("[0-9a-f]{32}")


def put(film: Path, *kept: Path, every: bool = False) -> str | None:
    """The code that says why it stayed, ``None`` once it is in the trash."""
    return _sync_delete_unless(
        film, lambda _hidden: None, lambda hidden: _gestures.put(
            hidden, film, "Test Movie", [(version, weight_of(version)) for version in kept], every=every,
        ),
    )


def put_id(media: Path, film: Path, *kept: Path, every: bool = False) -> str:
    before = {entry["id"] for entry in _trash.read_trash(media / TRASH)}
    assert put(film, *kept, every=every) is None
    [entry_id] = {entry["id"] for entry in _trash.read_trash(media / TRASH)} - before
    return entry_id


def change_card(card: Path, **values) -> None:
    card.write_text(json.dumps({**json.loads(card.read_text()), **values}))


def waiting(media: Path) -> list[dict]:
    return _trash.read_trash(media / TRASH)


def days_pass(media: Path, number: int, *, start: int = 0, limit: int = 30) -> list[int]:
    """One passage a day, deleting what is due whatever is kept. The days on which something was."""
    gone = []
    for day in range(start, start + number):
        for due in _sweep.count_a_day(media / TRASH, limit, START + day * A_DAY):
            assert not isinstance(_gestures.erase(media / TRASH, due.entry_id, by_hand=False), str)
            gone.append(day)
    return gone


def daily_task(monkeypatch, db) -> Callable[[int], Awaitable[None]]:
    """The task, once a day for so many days, each from the day after the last."""
    day = 0

    async def days_pass(number: int) -> None:
        nonlocal day
        await media_manager.save_categories(db, categories._categories_cache[:])
        for _ in range(number):
            monkeypatch.setattr(_task.time, "time", lambda now=START + day * A_DAY: now)
            await empty_trash(db)
            day += 1

    return days_pass


def full_disk(monkeypatch) -> None:
    """No room for the days written anew beside the others: they can only be written over."""
    replace = os.replace

    def refused(src, target):
        if Path(target).name == "days.json":
            raise OSError(errno.ENOSPC, "No space left on device")
        replace(src, target)

    monkeypatch.setattr(os, "replace", refused)


def media_folders(monkeypatch, *folders: Path) -> None:
    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(categories, "_categories_cache", [
        {"key": f"m{n}", "label": folder.name, "path": str(folder)} for n, folder in enumerate(folders)
    ])


def silent_disk(monkeypatch, module, silent: Path) -> None:
    """``module`` soon gives up on this media folder alone: the others have all the time they need, since a busy
    machine is no silent disk."""
    ask = module.ask

    async def give_up_on_it(folder, work, *args, seconds):
        assert seconds, "would wait for it for ever"
        return await ask(folder, work, *args, seconds=0.05 if Path(folder) == silent else None)

    monkeypatch.setattr(module, "ask", give_up_on_it)


def seen(folder: Path) -> dict[str, str]:
    """Every file there, what the trash writes for itself set aside, its entries under one name."""
    left = {}
    for path in sorted(folder.rglob("*")):
        parts = path.relative_to(folder).parts
        if path.is_file() and path.name.removesuffix(".part") not in {".ignore", ".embyignore", "card.json", "days.json"}:
            left["/".join("<id>" if ENTRY_RE.match(part) else part for part in parts)] = path.read_text()
    return left


async def trash(client) -> dict:
    response = await client.get(URL)
    assert response.status_code == 200, response.text
    return response.json()
