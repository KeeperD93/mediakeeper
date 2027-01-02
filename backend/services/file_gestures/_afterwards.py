"""Once files went, or bear another name, the media server looks at its libraries again: one look for all the gestures in a row."""
import asyncio
import logging

from core import database
from core.instance_role import may_reach_outside
from services.emby.library import refresh_library

logger = logging.getLogger("mediakeeper.file_gestures")

# No media server was set, which is no failure.
_NONE_SET = "no_active_media_source"
# MediaKeeper is leaving: it does not wait for long.
_LEAVING_S = 5.0
# A gesture often follows another, or is taken back, and each look goes through all the libraries.
_CALM_S = 60.0


class _Look:
    """The one that is to come."""
    task: asyncio.Task | None = None


def look_again_soon() -> None:
    """Ask for it after a while without any other gesture."""
    if _Look.task:
        _Look.task.cancel()
    _Look.task = asyncio.create_task(_look_again())


async def _look_again() -> None:
    await asyncio.sleep(_CALM_S)
    # From here on, another gesture asks for a look of its own.
    _Look.task = None
    await _look()


async def look_before_leaving() -> None:
    """Ask for the look that was to come: nobody would, once MediaKeeper is stopped."""
    if _Look.task is None or _Look.task.done():
        return
    _Look.task.cancel()
    _Look.task = None
    try:
        await asyncio.wait_for(_look(), _LEAVING_S)
    except Exception as exc:  # noqa: BLE001 -- the database may be gone already, and the rest has to be closed
        logger.warning("[FILES] The media server was not asked to look again: %r", exc)


async def _look() -> None:
    if not may_reach_outside():
        return
    async with database.AsyncSessionLocal() as db:
        told = await refresh_library(db)
    if told.get("error") not in {None, _NONE_SET}:
        logger.warning("[FILES] The media server was not asked to look again: %s", told["error"])


__all__ = ["look_again_soon", "look_before_leaving"]
