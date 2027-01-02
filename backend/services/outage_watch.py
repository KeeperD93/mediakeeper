"""What MediaKeeper cannot do without, watched on its own: the database, Emby and the room left on the disks.

Each outage has one alert, that names what is missing. What fails for want of it says nothing more
(``told_by_its_watch``): every task would otherwise send a message of its own for a single cause.
"""
import asyncio
import contextlib
import logging
import shutil
import threading
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from constants.background_jobs import EMBY_OUTAGE_TOLD_SETTING
from services.backup import resolve_backup_dir
from services.logs import LOG_DIR
from services.media_server_status import (
    WORKS,
    is_away,
    media_server_status,
    reason_of,
)
from services.monitoring import AlertType, alert_outages, outage_over, send_alert
from services.path_config import locked_backup_dir
from services.settings import get_setting, set_setting

logger = logging.getLogger("mediakeeper.watch")

WATCH_INTERVAL_SEC = 300
DB_TIMEOUT_SEC = 3.0
# Two in a row (~10 minutes) before alerting: a restart is no outage.
FAILURES_BEFORE_ALERT = 2
# In bytes, never in percent: five percent of a media disk is hundreds of gigabytes.
DISK_LOW_BYTES, DISK_FINE_BYTES = 2 * 1024**3, 3 * 1024**3


class Watch:
    """One thing watched. What the channel heard last is what is true: an alert silenced or lost is sent
    again at the next check, be it that of the outage or that of its end."""

    def __init__(self, down: AlertType, back: AlertType, *, told_down: bool = False) -> None:
        self._down, self._back = down, back
        self.failures = 0  # in a row, those of the last outage until its end is told
        self._works = True
        self.told_down = told_down

    async def failed(self, context: dict[str, Any] | None = None) -> None:
        self.failures = 1 if self._works else self.failures + 1
        self._works = False
        if self.failures >= FAILURES_BEFORE_ALERT and not self.told_down:
            self.told_down = await send_alert(self._down, {**(context or {}), "consecutive_failures": self.failures})

    async def works(self) -> None:
        self._works = True
        if self.told_down:
            # None was counted since a restart.
            self.told_down = not await send_alert(self._back, {"after_failures": self.failures} if self.failures else None)


async def told_by_its_watch(engine: AsyncEngine, *, asks_emby: bool = False) -> bool:
    """Whether what just failed did for want of the database, or of Emby when it asks it something."""
    try:
        async with AsyncSession(engine) as db:
            async with asyncio.timeout(DB_TIMEOUT_SEC):
                await db.execute(text("SELECT 1"))
            return asks_emby and is_away(await media_server_status(db))
    except Exception as exc:
        logger.warning("The database does not answer: %s", type(exc).__name__)
        return True


async def watch_media_server(engine: AsyncEngine) -> None:
    """What the channel heard is kept in the database: everything is often started again to end an
    outage, and its end is told all the same."""
    await asyncio.sleep(90)
    emby, kept = None, False
    while True:
        try:
            async with AsyncSession(engine) as db:
                if emby is None:
                    kept = bool(await get_setting(db, EMBY_OUTAGE_TOLD_SETTING))
                    emby = Watch(AlertType.EMBY_UNAVAILABLE, AlertType.EMBY_RECOVERED, told_down=kept)
                status = await media_server_status(db)
                if is_away(status):
                    await emby.failed({"reason": reason_of(status)})
                elif status == WORKS:
                    await emby.works()
                else:  # taken off the settings: neither away, nor back
                    emby = Watch(AlertType.EMBY_UNAVAILABLE, AlertType.EMBY_RECOVERED)
                if emby.told_down != kept:
                    await set_setting(db, EMBY_OUTAGE_TOLD_SETTING, "true" if emby.told_down else "")
                    kept = emby.told_down
        except Exception as exc:  # the database, that has a watch of its own
            logger.warning("Emby not asked: %s", type(exc).__name__)
        await asyncio.sleep(WATCH_INTERVAL_SEC)


def _room_left(folder: Path) -> tuple[int, int] | None:
    """The size of its disk, then the bytes free on it; ``None`` for a folder that is not there."""
    with contextlib.suppress(OSError):
        room = shutil.disk_usage(folder)
        return room.total, room.free
    return None


def _ask_apart(folder: Path) -> asyncio.Future[tuple[int, int] | None]:
    """In a thread nobody waits for. Those of the pool hold the end of the program: with a share that
    froze, the container would be killed, and the database with it."""
    loop = asyncio.get_running_loop()
    answer: asyncio.Future[tuple[int, int] | None] = loop.create_future()

    def ask() -> None:
        found = _room_left(folder)
        with contextlib.suppress(RuntimeError):  # the program ended meanwhile
            loop.call_soon_threadsafe(answer.set_result, found)

    threading.Thread(target=ask, name="disk-watch", daemon=True).start()
    return answer


class DiskWatch:
    """The disks MediaKeeper writes on: PostgreSQL stops on a full one, and no backup is made."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._questions: dict[str, asyncio.Future[tuple[int, int] | None]] = {}

    async def _folders(self) -> dict[str, Path]:
        folders = {"data": LOG_DIR}
        if locked := locked_backup_dir():
            return folders | {"backups": locked}
        try:
            async with asyncio.timeout(DB_TIMEOUT_SEC), AsyncSession(self._engine) as db:
                folders["backups"] = await resolve_backup_dir(db)
        except Exception as exc:
            logger.debug("Folder of the backups unknown: %s", type(exc).__name__)
        return folders

    async def look(self) -> None:
        for name, folder in (await self._folders()).items():
            asked = self._questions.get(name)
            # A share that no longer answers keeps the thread that asks: one waits for it, never one more at each look.
            if asked is None or asked.done():
                self._questions[name] = _ask_apart(folder)
        done, _ = await asyncio.wait(self._questions.values(), timeout=DB_TIMEOUT_SEC)
        # One disk has one size and one room left. Its number would not do: a NAS gives one to each shared folder.
        by_disk: dict[tuple[int, str], tuple[int, list[str]]] = {}
        for name, question in self._questions.items():
            if question in done and (found := question.result()):
                size, free = found
                by_disk.setdefault((size, f"{free / 1024**3:.1f} GB"), (free, []))[1].append(name)
        for (_, room), (free, names) in by_disk.items():
            if free < DISK_LOW_BYTES:
                await alert_outages(AlertType.DISK_NEARLY_FULL, names, {"holds": ", ".join(names), "free": room})
            elif free > DISK_FINE_BYTES:
                for name in names:
                    outage_over(AlertType.DISK_NEARLY_FULL, name)
