"""Learn from the media server what the history never kept of its titles.

The series of an episode, by its id: a play only kept its name, which a rename moves and two
series can share. And how long an imported title lasts: the tools a history comes from log the
time played and nothing else, so nothing tells whether such a play went to the end.

What is written stays for good, as only what is missing is ever asked about. So a title is
believed when the server holds it under that very id and it is still the one played: an id
counts from one on a server installed again, and the name of a series is no proof, since a
remake bears the name of the one it replaced. Whatever is in doubt stays empty. A title the
server recreated is not for here either: ``recreated`` runs just before, and moves the plays it
proves to be of a series onto its id.

One question answers both for a whole batch of titles, with the periodic library-cache pass.
No XP and no trophy comes out of it: the length stays apart from ``duration_ticks``, and no play
is declared watched to the end.
"""
import logging
import time
from collections.abc import Iterable, Mapping

from sqlalchemy import Row, and_, bindparam, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import IMPORTED_SESSION_KEY_PREFIXES, WATCH_ITEM_TYPES
from core.database import release_connection
from core.http_client import get_internal_client
from models.playback_stats import PlaybackCompletion, PlaybackSession
from services.settings import get_active_media_source
from services.title_evidence import Clues, plain, same_runtime

logger = logging.getLogger("mediakeeper.stats.aggregator")

_EPISODE = "Episode"
_SERIES = "Series"
_EMBY_TIMEOUT_SECONDS = 30.0
# Ids asked for in one call: well under the length of a query a reverse proxy may refuse.
_BATCH_SIZE = 100
_MAX_EPISODES = 5000
# Titles written between two commits, so nobody waits long for a row.
_WRITTEN_AT_ONCE = 200
# A title the server says nothing of is asked about less and less, up to once a day.
_FIRST_WAIT_SECONDS, _LONGEST_WAIT_SECONDS = 3600, 24 * 3600
_waits: dict[str, tuple[float, int]] = {}  # item id -> (asked again from, how long it waited)

_WITHOUT_SERIES = and_(PlaybackSession.item_type == _EPISODE, PlaybackSession.series_id.is_(None))
# A play of no time at all says nothing about its title: its length would only mislead.
_WITHOUT_LENGTH = and_(
    PlaybackSession.runtime_ticks.is_(None),
    # Not an IN: the updates sent together cannot carry its list.
    or_(*(PlaybackSession.item_type == kind for kind in sorted(WATCH_ITEM_TYPES))),
    PlaybackSession.watched_seconds > 0,
    or_(*(PlaybackSession.session_key.startswith(prefix, autoescape=True) for prefix in IMPORTED_SESSION_KEY_PREFIXES)),
)
# What a play says of its title. Plays that say the same are filled in together.
_SAID = (
    PlaybackSession.item_id, PlaybackSession.item_type, PlaybackSession.item_name,
    PlaybackSession.series_name, PlaybackSession.season_number, PlaybackSession.episode_number,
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

    async def _items(self, path: str, params: dict[str, str]) -> list[dict] | None:
        """``None`` when it did not answer, which says nothing about the titles."""
        if self._gone:
            return None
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
        return None

    async def titles(self, item_ids: list[str]) -> dict[str, dict]:
        """What the server says of each id, empty for one it does not hold. An id it was not
        asked about, or did not answer for, is absent."""
        found: dict[str, dict] = {}
        for start in range(0, len(item_ids), _BATCH_SIZE):
            batch = item_ids[start:start + _BATCH_SIZE]
            items = await self._items("/Items", {"Ids": ",".join(batch), "Fields": "SeriesId,SeriesName,RunTimeTicks"})
            if items is not None:
                found |= dict.fromkeys(batch, {}) | {str(item.get("Id") or ""): item for item in items}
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
            ) or []:
                key = (item.get("ParentIndexNumber"), item.get("IndexNumber"))
                if key in lengths:
                    twice.add(key)  # two episodes under one number cannot be told apart
                lengths[key] = item.get("RunTimeTicks") or 0
            self._episodes[series_id] = {key: ticks for key, ticks in lengths.items() if key not in twice}
        return self._episodes[series_id].get((season, number))


def _same_name(said: str | None, held: str | None) -> bool:
    """Two empty names are no match."""
    return plain(said) != "" and plain(said) == plain(held)


def _same_numbers(play: Row, title: Mapping) -> bool:
    numbers = (play.season_number, play.episode_number)
    return None not in numbers and numbers == (title.get("ParentIndexNumber"), title.get("IndexNumber"))


def _is_series(title: Mapping) -> bool:
    """An import can name the series in place of its episode."""
    return title.get("Type") == _SERIES


def _is_the_one_played(play: Row, title: Mapping) -> bool:
    """Whether the server still holds, under that id, what was played."""
    if play.item_type != _EPISODE:
        return title.get("Type") == play.item_type and _same_name(play.item_name, title.get("Name"))
    if _is_series(title):
        return _same_name(play.series_name, title.get("Name"))
    if title.get("Type") != _EPISODE:
        return False
    if _same_name(play.series_name, title.get("SeriesName")):
        return True
    # A series renamed since: the same place in it, and the same length.
    played, held = (Clues.of(runtimes=[ticks]) for ticks in (play.duration_ticks, title.get("RunTimeTicks")))
    return _same_numbers(play, title) and same_runtime(played, held)


async def _length(play: Row, title: Mapping, server: _Server) -> int | None:
    if _is_series(title):
        return await server.episode_length(play.item_id, play.season_number, play.episode_number)
    if play.item_type == _EPISODE and not (_same_numbers(play, title) or _same_name(play.item_name, title.get("Name"))):
        return None
    return title.get("RunTimeTicks")


def _due(item_ids: Iterable[str]) -> list[str]:
    now = time.monotonic()
    return sorted(item_id for item_id in item_ids if item_id and _waits.get(item_id, (0, 0))[0] <= now)


def _space_out(asked: Iterable[str], still_missing: set[str]) -> None:
    now = time.monotonic()
    for item_id in asked:
        _, waited = _waits.pop(item_id, (0, 0))
        if item_id in still_missing:
            wait = min(max(waited * 2, _FIRST_WAIT_SECONDS), _LONGEST_WAIT_SECONDS)
            _waits[item_id] = (now + wait, wait)


async def _fill(db: AsyncSession, column, missing, found: list[tuple[Row, str | int]]) -> None:
    """Write ``column`` on the plays that say the same of their title and still miss it."""
    stmt = (
        update(PlaybackSession.__table__)
        .where(missing, *(said.is_not_distinct_from(bindparam(f"said_{said.key}", type_=said.type)) for said in _SAID))
        .values({column.key: bindparam("found", type_=column.type)})
    )
    for start in range(0, len(found), _WRITTEN_AT_ONCE):
        await db.execute(stmt, [
            {"found": value, **{f"said_{said.key}": getattr(play, said.key) for said in _SAID}}
            for play, value in found[start:start + _WRITTEN_AT_ONCE]
        ])
        await db.commit()


async def _align_completions(db: AsyncSession) -> None:
    """A title counted as watched is a copy of its play: it takes the series the play now has."""
    series_id = (
        select(PlaybackSession.series_id).where(PlaybackSession.id == PlaybackCompletion.session_id).scalar_subquery()
    )
    await db.execute(
        update(PlaybackCompletion)
        .where(
            PlaybackCompletion.item_type == _EPISODE, PlaybackCompletion.series_id.is_(None), series_id.is_not(None),
        )
        .values(series_id=series_id)
        .execution_options(synchronize_session=False)
    )
    await db.commit()


async def repair_play_titles(db: AsyncSession) -> dict:
    """Fill in the series of the episodes and the length of the imported titles still unknown.

    Counts titles, not plays: ``missing`` something, ``asked`` about, then found."""
    source = await get_active_media_source(db)
    if not source or source.get("source") not in ("emby", "jellyfin"):
        return {"error": "no_active_media_source"}
    url = source.get("url", "").rstrip("/")
    api_key = source.get("api_key", "")
    if not url or not api_key:
        return {"error": "missing_url_or_api_key"}

    plays = (await db.execute(
        select(
            *_SAID, PlaybackSession.duration_ticks,
            _WITHOUT_SERIES.label("no_series"), _WITHOUT_LENGTH.label("no_length"),
        ).where(or_(_WITHOUT_SERIES, _WITHOUT_LENGTH)).distinct()
    )).all()
    # The answers can take minutes: they are awaited without a connection of the pool.
    await release_connection(db)
    server = _Server(url, api_key)
    titles = await server.titles(_due({play.item_id for play in plays}))
    series, lengths, still_missing = [], [], set()
    for play in plays:
        title = titles.get(play.item_id)
        if title is None:
            continue
        known = _is_the_one_played(play, title)
        if play.no_series:
            series_id = str(title.get("Id" if _is_series(title) else "SeriesId") or "") if known else ""
            series.append((play, series_id)) if series_id else still_missing.add(play.item_id)
        if play.no_length:
            length = await _length(play, title, server) if known else None
            lengths.append((play, length)) if length else still_missing.add(play.item_id)
    _space_out(titles, still_missing)
    await _fill(db, PlaybackSession.series_id, _WITHOUT_SERIES, series)
    await _fill(db, PlaybackSession.runtime_ticks, _WITHOUT_LENGTH, lengths)
    await _align_completions(db)
    result = {
        "missing": len({play.item_id for play in plays}), "asked": len(titles),
        "series": len({play.item_id for play, _ in series}), "lengths": len({play.item_id for play, _ in lengths}),
        "calls": server.calls,
    }
    if server.calls:
        logger.info(
            "[PLAY_TITLES] %s titles missing something, %s asked about in %s calls: %s series and %s lengths found",
            result["missing"], result["asked"], result["calls"], result["series"], result["lengths"],
        )
    return result
