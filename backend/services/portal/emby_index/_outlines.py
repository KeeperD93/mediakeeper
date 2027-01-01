"""What TMDB lists of the series somebody watched and no library holds any more.

One removed as soon as it was finished never waited for a trophy to count it: the list of its episodes says
if it was. Of a series that goes on, only the seasons that are over are: it has more to come.
"""
import logging
from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from constants.libraries import MOST_EPISODES_IN_A_FILE
from constants.tmdb_status import TMDB_TERMINAL_STATUSES
from core.database import insert_into, release_connection
from models.library_title import LibraryTitle
from models.playback_stats import PlaybackSession
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.removed_title import RemovedTitle
from models.portal.series_outline import SeriesOutline
from services.portal.named_ids import is_named
from services.portal.played_ids import played_ids
from services.portal.trophy_rules import (
    SETTLING,
    are_known,
    goes_beyond,
    load_libraries,
)
from services.watchlist_scanner import TmdbSilent, ask_tmdb

logger = logging.getLogger("mediakeeper.portal.emby_index")

# One with nothing to say, or not of every season, may have ended since, or have come back and been watched to its end.
_ASK_AGAIN_AFTER = timedelta(days=30)
# Readings that missed a series, a day of them: it is leaving. Its titles do a week after, and with them how the library
# numbered it.
_GONE_AFTER = 24
# Stands for what a series that goes on has yet to bring, that nobody can have finished: nothing reads the specials.
_TO_COME = 0

# Every series there is or was, by each id it had. Without a year, the media server had not recognised it: it was found by
# its name alone, and can be another one, unless the titles of its episodes prove it (``named_series``).
_NUMBERED = union_all(*(
    select(model.tmdb_id, model.emby_item_id).where(
        model.media_type == "tv", or_(model.production_year.is_not(None), is_named(model.emby_item_id)),
    )
    for model in (EmbyTmdbIndex, RemovedTitle)
)).subquery()

type _Seasons = dict[int, list[int] | None]
# The season and the number of an episode, and whether it was found to be of the series by its title (``named_series``).
type _Played = tuple[int, int, bool]


class _OutOfCallsError(Exception):
    pass


class _Tmdb:
    """TMDB, for as many questions as this scan has left."""

    def __init__(self, db: AsyncSession, calls: float) -> None:
        self._db, self._calls = db, calls

    async def ask(self, path: str) -> dict:
        """Empty for what it does not know. Raises ``TmdbSilent`` when it does not answer."""
        if self._calls <= 0:
            raise _OutOfCallsError
        self._calls -= 1
        return await ask_tmdb(self._db, path, strict=True, patient=True) or {}


async def outline_gone_series(db: AsyncSession, calls: float) -> int:
    """Ask TMDB about the next of them, in ``calls`` at most, ``inf`` for all of them. Returns how many are left for the next scans.

    Each answer is committed as it comes: the next scan goes on with one cut short."""
    await _remember_held(db)
    libraries = await load_libraries(db)
    if not libraries or not are_known(libraries):
        return 0  # Every series would pass for gone.
    now, tmdb = datetime.now(UTC), _Tmdb(db, calls)
    waiting = await _waiting(db, now)
    left = len(waiting)
    try:
        for tmdb_id in waiting:
            played = await _episodes_played(db, tmdb_id)
            await release_connection(db)
            seasons = await _seasons_of(tmdb, tmdb_id, played, now)
            left -= await _store(db, tmdb_id, seasons, now, played)
    except TmdbSilent:
        logger.warning("[EMBY_INDEX] TMDB did not answer about a series no library holds any more")
    except _OutOfCallsError:
        logger.debug("[EMBY_INDEX] no question left for TMDB in this scan")
    if waiting:
        logger.info("[EMBY_INDEX] Series no library holds any more: %s asked about, %s left", len(waiting) - left, left)
    return left


async def count_gone_to_ask(db: AsyncSession) -> int | None:
    """How many of them TMDB is still to be asked about. ``None`` as long as nobody can tell which are gone."""
    libraries = await load_libraries(db)
    return len(await _waiting(db, datetime.now(UTC))) if libraries and are_known(libraries) else None


async def _waiting(db: AsyncSession, now: datetime) -> list[int]:
    """Those to ask about. In no order: one TMDB never answers about would otherwise stop each scan at the same place."""
    numbered, played = _NUMBERED, played_ids()
    held = select(LibraryTitle.tmdb_id).where(LibraryTitle.item_type == "Episode", LibraryTitle.tmdb_id.is_not(None))
    rows = await db.execute(
        select(numbered.c.tmdb_id, SeriesOutline.seasons, SeriesOutline.held)
        .join(played, played.c.item_id == numbered.c.emby_item_id)
        .outerjoin(SeriesOutline, SeriesOutline.tmdb_id == numbered.c.tmdb_id)
        .where(
            numbered.c.tmdb_id.not_in(held),
            or_(SeriesOutline.asked_at.is_(None), SeriesOutline.asked_at < now - _ASK_AGAIN_AFTER),
        )
        .order_by(func.random())
    )
    return list(dict.fromkeys(
        tmdb_id for tmdb_id, seasons, held_before in rows
        if not seasons or None in seasons.values() or goes_beyond(held_before, seasons)
    ))


async def _episodes_played(db: AsyncSession, tmdb_id: int) -> set[_Played]:
    """By anybody and to the end or not: nobody has finished more. Under every id the series has by now: ``named_series``
    links plays to it while a scan goes on."""
    item_ids = (await db.scalars(select(_NUMBERED.c.emby_item_id).where(_NUMBERED.c.tmdb_id == tmdb_id))).all()
    played = await db.execute(
        select(PlaybackSession.season_number, PlaybackSession.episode_number, PlaybackSession.series_id).where(
            # Some imported plays only bear the id of their series.
            or_(PlaybackSession.series_id.in_(item_ids), PlaybackSession.item_id.in_(item_ids)),
            PlaybackSession.season_number > 0, PlaybackSession.episode_number.is_not(None),
        ).distinct()
    )
    return {(season, episode, is_named(series_id or "")) for season, episode, series_id in played}


async def _remember_held(db: AsyncSession) -> None:
    """The episodes the libraries held of each series that is leaving them, with those they held of it before: one can
    leave season by season. TMDB may only answer, or list them all, once the libraries have forgotten."""
    numbered = and_(LibraryTitle.item_type == "Episode", LibraryTitle.tmdb_id.is_not(None))
    here = select(LibraryTitle.tmdb_id).where(numbered, LibraryTitle.missed_readings < _GONE_AFTER)
    leaving: dict[int, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    for tmdb_id, season, first, last in await db.execute(select(
        LibraryTitle.tmdb_id, LibraryTitle.season_number, LibraryTitle.episode_number,
        func.coalesce(LibraryTitle.last_episode_number, LibraryTitle.episode_number),
    ).where(
        numbered, LibraryTitle.tmdb_id.not_in(here), LibraryTitle.season_number > 0, LibraryTitle.episode_number.is_not(None),
    )):
        leaving[tmdb_id][str(season)].update(range(first, last + 1 if last - first < MOST_EPISODES_IN_A_FILE else first + 1))
    if not leaving:
        return
    known = {tmdb_id: held for tmdb_id, held in await db.execute(
        select(SeriesOutline.tmdb_id, SeriesOutline.held).where(SeriesOutline.held.is_not(None))
    )}
    rows = []
    for tmdb_id, seasons in sorted(leaving.items()):
        for season, before in known.get(tmdb_id, {}).items():
            seasons[season].update(before)
        held = {season: sorted(numbers) for season, numbers in seasons.items()}
        if held != known.get(tmdb_id):
            rows.append({"tmdb_id": tmdb_id, "held": held})
    if rows:
        upsert = insert_into(db, SeriesOutline)
        await db.execute(upsert.on_conflict_do_update(index_elements=["tmdb_id"], set_={"held": upsert.excluded.held}), rows)
        await db.commit()


def _is_over(episodes: Sequence[dict], now: datetime) -> bool:
    """Whether a season of a series that goes on came out whole two weeks ago at least. One of its episodes without a
    date did if a later one has: it went on without it."""
    days = [episode.get("air_date") or "" for episode in episodes]
    return bool(days[-1]) and max(days) <= (now - SETTLING).date().isoformat()


async def _seasons_of(tmdb: _Tmdb, tmdb_id: int, played: Collection[_Played], now: datetime) -> _Seasons | None:
    """``None`` when nobody can be told to have finished any of it. One episode played beyond the list says that the
    library numbered them otherwise, or took it for another series.

    Unless a proof by the titles came with it: in a season TMDB lists, it is one more that everybody has to have seen."""
    series = await tmdb.ask(f"/tv/{tmdb_id}")
    ended = (series.get("status") or "").lower() in TMDB_TERMINAL_STATUSES
    counts = {
        season["season_number"]: season["episode_count"] for season in series.get("seasons") or ()
        if season.get("season_number") and season.get("episode_count")  # The specials aside.
    }
    seasons: _Seasons = dict.fromkeys(counts)
    seen = Counter(season for season, _ in {(season, episode) for season, episode, _ in played})
    for number, count in counts.items():
        if count <= seen[number]:
            episodes = (await tmdb.ask(f"/tv/{tmdb_id}/season/{number}")).get("episodes") or ()
            numbers = [episode.get("episode_number") for episode in episodes]
            if len(numbers) == count and None not in numbers and (ended or _is_over(episodes, now)):
                seasons[number] = numbers
    seasons = {
        number: listed and sorted({*listed, *(episode for season, episode, proved in played if proved and season == number)})
        for number, listed in seasons.items()
    }
    if any(season not in counts or episode not in (seasons[season] or [episode]) for season, episode, _ in played):
        return None
    if not any(seasons.values()):
        return None
    return seasons if ended else {_TO_COME: None, **seasons}


async def _store(db: AsyncSession, tmdb_id: int, seasons: _Seasons | None, now: datetime, played: Collection[_Played]) -> bool:
    """Unless something else of it was ``played`` since, which this list was read next to: the next scan asks again.

    Looked at with the row held: whoever links plays to the series takes it last, and waits here or has already written."""
    upsert = insert_into(db, SeriesOutline)
    await db.execute(upsert.values(tmdb_id=tmdb_id, seasons=seasons, asked_at=now).on_conflict_do_update(
        index_elements=["tmdb_id"], set_={"seasons": upsert.excluded.seasons, "asked_at": upsert.excluded.asked_at},
    ))
    if await _episodes_played(db, tmdb_id) != played:
        await db.rollback()
        return False
    await db.commit()
    return True
