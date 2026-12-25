"""Tells the followers of a series about the episodes that have just landed in the library.

Read from the list of what each library holds, which the hourly pass keeps: the index only knows of
titles, not of episodes. A season copied over half an hour is so told in one go, and the media
server is asked nothing more.
"""
import logging
from datetime import UTC, datetime, timedelta
from itertools import batched
from typing import Final

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.db_locks import LOCK_FOLLOWED_SERIES
from constants.notifications import (
    FOLLOWED_SERIES_READING_SETTING,
    NOTIF_FOLLOWED_SERIES,
)
from constants.tmdb_media import TMDB_MEDIA_TV
from core.database import lock_until_commit
from core.datetimes import assume_utc
from models.playback_stats import LibraryCache
from models.portal.follow import FollowedSeries, SeriesFollow
from services.portal import notifications as notifs
from services.portal.adult_filter import MarkedTitles
from services.portal.adult_marks_cache import confirmed_marks
from services.portal.requests_heard import heard_from_requests
from services.settings import get_setting, set_setting

from ._episodes import (
    Episode,
    account_for,
    episodes_held,
    first_look,
    packed,
    unpacked,
)
from ._readers import readers_among

logger = logging.getLogger("mediakeeper.portal.follows")

# The pass that tells a member their request is available comes every five minutes, and says more:
# it gets the time to speak first.
_LEFT_TO_THE_REQUESTS: Final[timedelta] = timedelta(minutes=15)
_SERIES_AT_ONCE: Final[int] = 100


async def announce_new_episodes(db: AsyncSession) -> int:
    """One notification by series for each follower, with how many episodes landed since the last
    reading of the libraries. Nothing is done twice for one reading."""
    reading = assume_utc(await db.scalar(select(func.max(LibraryCache.updated_at))))
    if reading is None or datetime.now(UTC) - reading < _LEFT_TO_THE_REQUESTS:
        return 0
    mark = await get_setting(db, FOLLOWED_SERIES_READING_SETTING)
    if mark == reading.isoformat():
        return 0

    # The last reading that did not show them: whatever a member heard since can be about them.
    since = datetime.fromisoformat(mark) if mark else reading - timedelta(days=1)
    marked = await confirmed_marks(db)
    # Forgotten once nobody follows it: followed again later on, it starts from what is there then.
    await db.execute(delete(FollowedSeries).where(FollowedSeries.tmdb_id.not_in(select(SeriesFollow.tmdb_id))))
    await db.commit()
    series = (await db.scalars(select(SeriesFollow.tmdb_id).distinct().order_by(SeriesFollow.tmdb_id))).all()
    told = 0
    for some in batched(series, _SERIES_AT_ONCE, strict=False):
        held = await episodes_held(db, some)
        states = await db.execute(
            select(FollowedSeries.tmdb_id, FollowedSeries.known_episodes).where(FollowedSeries.tmdb_id.in_(some))
        )
        known = {state.tmdb_id: state.known_episodes for state in states}
        for tmdb_id in some:
            if tmdb_id not in known:  # Followed while its row was being deleted.
                await account_for(db, tmdb_id)
                await db.commit()
            elif known[tmdb_id] is None or held[tmdb_id] - unpacked(known[tmdb_id]):
                told += await _catch_up(db, tmdb_id, held[tmdb_id], reading, since, marked)
    # Two passes at once would both write the first mark there is.
    await lock_until_commit(db, LOCK_FOLLOWED_SERIES)
    await set_setting(db, FOLLOWED_SERIES_READING_SETTING, reading.isoformat())
    if told:
        logger.info("[FOLLOWS] %d follower(s) told about new episodes", told)
    return told


async def _catch_up(
    db: AsyncSession, tmdb_id: int, held: set[Episode], reading: datetime, since: datetime, marked: MarkedTitles,
) -> int:
    """Have these episodes known, and the followers told about those that were not, in one commit."""
    # Locked: a second pass waits here, then finds that nothing is new any more.
    state = (await db.scalars(
        select(FollowedSeries).where(FollowedSeries.tmdb_id == tmdb_id)
        .with_for_update().execution_options(populate_existing=True)
    )).one_or_none()
    told = 0
    if state is None:  # The last follower left meanwhile, and a second pass deleted it.
        pass
    elif state.known_episodes is None:
        state.known_episodes = await first_look(db, tmdb_id)
    elif fresh := held - unpacked(state.known_episodes):
        told = await _tell(db, tmdb_id, fresh, reading, since, marked)
        state.known_episodes = packed(unpacked(state.known_episodes) | fresh)
    await db.commit()
    return told


async def _tell(
    db: AsyncSession, tmdb_id: int, episodes: set[Episode], reading: datetime, since: datetime, marked: MarkedTitles,
) -> int:
    # Whoever followed it after that reading found these episodes on its page.
    follows = (await db.execute(
        select(SeriesFollow.user_id, SeriesFollow.title, SeriesFollow.is_adult)
        .where(SeriesFollow.tmdb_id == tmdb_id, SeriesFollow.created_at < reading).order_by(SeriesFollow.id)
    )).all()
    titles = {follow.user_id: follow.title for follow in follows}
    # As TMDB gave it last: one it had no genre for yet counted as adult.
    adult = (tmdb_id, TMDB_MEDIA_TV) in marked or any(follow.is_adult for follow in follows[-1:])
    readers = await readers_among(db, titles, adult=adult)
    heard = await heard_from_requests(db, readers, tmdb_id, since)
    alike: dict[tuple[str, int], list[int]] = {}
    for user_id in readers:
        count = sum(not any(asked.covers(*episode) for asked in heard[user_id]) for episode in episodes)
        if count:
            alike.setdefault((titles[user_id], count), []).append(user_id)
    told = 0
    for (title, count), user_ids in alike.items():
        told += await notifs.create_many(db, user_ids, NOTIF_FOLLOWED_SERIES, {
            "tmdb_id": tmdb_id, "media_type": TMDB_MEDIA_TV, "title": title, "count": count,
        })
    return told
