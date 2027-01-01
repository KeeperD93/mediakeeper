"""What a playback entry of the Emby activity log is about: its title and its device.

Emby writes both in a sentence, in the language of the server: they are found by the ids the entry
bears instead. Emby names the title, the plays MediaKeeper recorded name one that is gone since, and the device.
"""
import logging
import time
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import NamedTuple

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from core.datetimes import assume_utc
from core.http_client import get_internal_client
from models.playback_stats import PlaybackSession

from .config import _get_emby_config

logger = logging.getLogger("mediakeeper.emby")

PLAYBACK_START = "playback.start"
PLAYBACK_TYPES = frozenset({PLAYBACK_START, "playback.stop"})
# The collector sees a play within a minute of its start, and the clocks can differ a little.
_SAME_START = timedelta(minutes=3)
_LONGEST_PLAY = timedelta(days=1)
_TITLE_TTL = 300  # seconds
_titles: dict[str, tuple["Title | None", float]] = {}


class Title(NamedTuple):
    name: str
    series: str | None
    season: int | None
    episode: int | None

    @property
    def shown(self) -> str:
        """The series, the number of its episode and its name."""
        if not self.series:
            return self.name
        if self.season is None or self.episode is None:
            return f"{self.series} - {self.name}"
        return f"{self.series} S{self.season:02d}E{self.episode:02d} - {self.name}"


def reset_titles() -> None:
    """Forget the titles — used by tests."""
    _titles.clear()


async def describe(db: AsyncSession, entries: list[dict]) -> list[dict[str, str]]:
    """``media``, ``title`` and ``device`` of each entry, in their order. Nothing for one that is not a playback."""
    dates = {id(entry): date for entry in entries if entry.get("ItemId") and (date := _date_of(entry))}
    if not dates:
        return [{} for _ in entries]
    item_ids = {entry["ItemId"] for entry in entries if id(entry) in dates}
    plays = (await db.execute(
        select(
            PlaybackSession.item_id, PlaybackSession.item_name, PlaybackSession.series_name,
            PlaybackSession.season_number, PlaybackSession.episode_number, PlaybackSession.user_id,
            PlaybackSession.started_at, PlaybackSession.client_name, PlaybackSession.device_name,
        ).where(
            # Not an older one: a server installed again gives the same ids to other titles.
            PlaybackSession.item_id.in_(item_ids), PlaybackSession.started_at >= min(dates.values()) - _LONGEST_PLAY,
        ).order_by(PlaybackSession.started_at)
    )).all()
    titles = {
        play.item_id: Title(play.item_name, play.series_name, play.season_number, play.episode_number) for play in plays
    } | await _from_emby(db, item_ids)
    return [
        {
            "media": title.shown, "title": title.series or title.name,
            "device": _device_of(entry, dates[id(entry)], plays),
        } if id(entry) in dates and (title := titles.get(entry["ItemId"])) else {}
        for entry in entries
    ]


def _date_of(entry: dict) -> datetime | None:
    """When a playback entry was written; ``None`` for the others."""
    if entry.get("Type") not in PLAYBACK_TYPES:
        return None
    try:
        return assume_utc(datetime.fromisoformat(entry["Date"]))
    except (KeyError, TypeError, ValueError):
        return None


def _device_of(entry: dict, date: datetime, plays: Sequence[Row]) -> str:
    """The device of the play this entry tells the start of. Empty when it is not known."""
    if entry["Type"] != PLAYBACK_START:
        return ""
    near = [
        (abs(started_at - date), play.device_name or play.client_name or "") for play in plays
        if play.item_id == entry["ItemId"] and play.user_id == entry.get("UserId")
        and (started_at := assume_utc(play.started_at))
    ]
    gap, device = min(near, default=(_SAME_START, ""))
    return device if gap < _SAME_START else ""


async def _from_emby(db: AsyncSession, item_ids: set[str]) -> dict[str, Title]:
    """As Emby names them now. Kept a while, as is that it no longer has one."""
    now = time.monotonic()
    for item_id in [item_id for item_id, (_, until) in _titles.items() if until < now]:
        del _titles[item_id]
    missing = item_ids - _titles.keys()
    if missing and (config := await _get_emby_config(db)):
        url, api_key = config
        await release_connection(db)
        try:
            answer = await get_internal_client().get(
                f"{url}/Items", params={"Ids": ",".join(sorted(missing))}, headers={"X-Emby-Token": api_key},
            )
            answer.raise_for_status()
            found = {item["Id"]: item for item in answer.json()["Items"]}
        except Exception as e:
            logger.warning("[EMBY] titles of the activity not read: %r", e)
        else:
            _titles.update({item_id: (_title_of(found.get(item_id)), now + _TITLE_TTL) for item_id in missing})
    return {item_id: title for item_id in item_ids if (title := _titles.get(item_id, (None, 0))[0])}


def _title_of(item: dict | None) -> Title | None:
    if not item or not item.get("Name"):
        return None
    return Title(item["Name"], item.get("SeriesName"), item.get("ParentIndexNumber"), item.get("IndexNumber"))
