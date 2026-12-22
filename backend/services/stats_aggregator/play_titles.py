"""Learn from the media server what the history never kept of its titles.

The series of an episode, by its id: a play only kept its name, which a rename moves and two
series can share. And how long an imported title lasts: the tools a history comes from log the
time played and nothing else, so nothing tells whether such a play went to the end.

One question answers both for a whole batch of titles. Run with the periodic library-cache
pass, and idempotent: only the plays still missing something are asked about, so what is left
in the end is what the server no longer holds. No XP and no trophy comes out of it: the length
stays apart from ``duration_ticks``, and no play is declared watched to the end.
"""
import logging

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import IMPORTED_SESSION_KEY_PREFIXES, WATCH_ITEM_TYPES
from core.http_client import get_internal_client
from models.playback_stats import PlaybackCompletion, PlaybackSession
from services.settings import get_active_media_source

logger = logging.getLogger("mediakeeper.stats.aggregator")

_EPISODE = "Episode"
_SERIES = "Series"
_EMBY_TIMEOUT_SECONDS = 30.0
# Ids asked for in one call: well under the length of a query a reverse proxy may refuse.
_BATCH_SIZE = 100
_MAX_EPISODES = 5000

_WITHOUT_SERIES = and_(PlaybackSession.item_type == _EPISODE, PlaybackSession.series_id.is_(None))
# A play of no time at all says nothing about its title: its length would only mislead.
_WITHOUT_LENGTH = and_(
    PlaybackSession.runtime_ticks.is_(None),
    PlaybackSession.item_type.in_(WATCH_ITEM_TYPES),
    PlaybackSession.watched_seconds > 0,
    or_(*(PlaybackSession.session_key.startswith(prefix, autoescape=True) for prefix in IMPORTED_SESSION_KEY_PREFIXES)),
)


class _Server:
    """The media server, asked as few times as possible, and no more once it stops answering:
    what it said until then is right, and the next pass asks for the rest."""

    def __init__(self, url: str, api_key: str) -> None:
        self._url, self._headers = url, {"X-Emby-Token": api_key}
        self._client = get_internal_client()
        self._episodes: dict[str, dict[tuple[int, int], int]] = {}
        self._gone = False
        self.calls = 0

    async def _items(self, path: str, params: dict[str, str]) -> list[dict]:
        if self._gone:
            return []
        self.calls += 1
        try:
            res = await self._client.get(
                f"{self._url}{path}", params=params, headers=self._headers, timeout=_EMBY_TIMEOUT_SECONDS,
            )
            if res.status_code == 200:
                return (res.json() or {}).get("Items") or []
            logger.warning("[PLAY_TITLES] the media server answered %s", res.status_code)
        except Exception:
            self._gone = True
            logger.warning("[PLAY_TITLES] media server unreachable, the rest is for later", exc_info=True)
        return []

    async def titles(self, item_ids: list[str]) -> dict[str, dict]:
        """What the server says of each id. One it no longer holds is absent from the answer."""
        found = {}
        for start in range(0, len(item_ids), _BATCH_SIZE):
            batch = ",".join(item_ids[start:start + _BATCH_SIZE])
            for item in await self._items("/Items", {"Ids": batch, "Fields": "SeriesId,RunTimeTicks"}):
                found[str(item.get("Id") or "")] = item
        return found

    async def episode_length(self, series_id: str, season: int | None, number: int | None) -> int | None:
        """The length of an episode known by its numbers alone, its series being read once."""
        if season is None or number is None:
            return None
        if series_id not in self._episodes:
            lengths: dict[tuple[int, int], int] = {}
            twice = set()
            for item in await self._items(
                f"/Shows/{series_id}/Episodes", {"Fields": "RunTimeTicks", "Limit": str(_MAX_EPISODES)},
            ):
                key = (item.get("ParentIndexNumber"), item.get("IndexNumber"))
                if key in lengths:
                    twice.add(key)  # two episodes under one number cannot be told apart
                lengths[key] = item.get("RunTimeTicks") or 0
            self._episodes[series_id] = {key: ticks for key, ticks in lengths.items() if key not in twice}
        return self._episodes[series_id].get((season, number))


async def repair_play_titles(db: AsyncSession) -> dict:
    """Stamp the series of every episode and the length of every imported title still unknown."""
    source = await get_active_media_source(db)
    if not source or source.get("source") not in ("emby", "jellyfin"):
        return {"error": "no_active_media_source"}
    url = source.get("url", "").rstrip("/")
    api_key = source.get("api_key", "")
    if not url or not api_key:
        return {"error": "missing_url_or_api_key"}

    rows = (await db.execute(
        select(PlaybackSession, _WITHOUT_SERIES.label("no_series"), _WITHOUT_LENGTH.label("no_length"))
        .where(or_(_WITHOUT_SERIES, _WITHOUT_LENGTH))
    )).all()
    orphans = [play for play, no_series, _ in rows if no_series]
    unmeasured = [play for play, _, no_length in rows if no_length]
    server = _Server(url, api_key)
    titles = await server.titles(sorted({play.item_id for play, _, _ in rows if play.item_id}))
    for play in orphans:
        play.series_id = _series_id(titles.get(play.item_id, {}))
    for play in unmeasured:
        play.runtime_ticks = await _length(play, titles.get(play.item_id, {}), server) or None
    await _series_by_name(db, [play for play in orphans if play.series_id is None])
    await _align_completions(db)
    result = {
        "candidates": len(rows),
        "series": sum(play.series_id is not None for play in orphans),
        "lengths": sum(play.runtime_ticks is not None for play in unmeasured),
        "calls": server.calls,
    }
    await db.commit()
    if rows:
        logger.info(
            "[PLAY_TITLES] %s plays asked about in %s calls: %s/%s series and %s/%s lengths found",
            len(rows), server.calls, result["series"], len(orphans), result["lengths"], len(unmeasured),
        )
    return result


def _series_id(title: dict) -> str | None:
    """The series of the title played. An import can hold a series in place of its episode."""
    return str(title.get("Id" if title.get("Type") == _SERIES else "SeriesId") or "") or None


async def _length(play: PlaybackSession, title: dict, server: _Server) -> int | None:
    if title.get("Type") == _SERIES:
        return await server.episode_length(play.item_id, play.season_number, play.episode_number)
    return title.get("RunTimeTicks")


async def _series_by_name(db: AsyncSession, plays: list[PlaybackSession]) -> None:
    """An episode gone from the server follows the other plays of its series, when a single
    series of the history bears that name."""
    if not plays:
        return
    ids: dict[str, set[str]] = {}
    for name, series_id in (await db.execute(
        select(PlaybackSession.series_name, PlaybackSession.series_id)
        .where(PlaybackSession.series_name.is_not(None), PlaybackSession.series_id.is_not(None)).distinct()
    )).all():
        ids.setdefault(name, set()).add(series_id)
    for play in plays:
        if len(ids.get(play.series_name, ())) == 1:
            [play.series_id] = ids[play.series_name]


async def _align_completions(db: AsyncSession) -> None:
    """A title counted as watched is a copy of its play: it takes the series the play now has."""
    rows = (await db.execute(
        select(PlaybackCompletion, PlaybackSession.series_id)
        .join(PlaybackSession, PlaybackSession.id == PlaybackCompletion.session_id)
        .where(PlaybackCompletion.series_id.is_distinct_from(PlaybackSession.series_id))
    )).all()
    for done, series_id in rows:
        done.series_id = series_id
