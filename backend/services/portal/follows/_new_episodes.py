"""Tells the followers of a series about the episodes that have just landed in the library.

Read from the list of what each library holds, which the hourly pass keeps: the index only knows of
titles, not of episodes. A season copied over half an hour is so told in one go, and the media
server is asked nothing more.
"""
import json
import logging
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from itertools import batched
from typing import Final

from sqlalchemy import delete, select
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
# What a request said for so long before the first reading of a library is about what it shows.
_BEFORE_THE_FIRST: Final[timedelta] = timedelta(days=1)
_SERIES_AT_ONCE: Final[int] = 100


async def announce_new_episodes(db: AsyncSession) -> int:
    """One notification by series for each follower, with how many episodes landed since the last
    reading of the libraries. Nothing is done twice for one reading."""
    libraries = await db.execute(select(LibraryCache.lib_id, LibraryCache.updated_at))
    readings = {lib_id: at for lib_id, updated_at in libraries if (at := assume_utc(updated_at))}
    if not readings or datetime.now(UTC) - (reading := max(readings.values())) < _LEFT_TO_THE_REQUESTS:
        return 0
    mark = json.loads(await get_setting(db, FOLLOWED_SERIES_READING_SETTING) or "{}")
    before = {lib_id: datetime.fromisoformat(at) for lib_id, at in mark.items()}
    if reading in before.values():
        return 0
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
            elif known[tmdb_id] is None or held[tmdb_id].keys() - unpacked(known[tmdb_id]):
                # The last reading that did not show each: whatever a member heard since can be about it.
                # One library can miss its turn, and another be read meanwhile.
                since = {
                    episode: min(before.get(lib_id, reading - _BEFORE_THE_FIRST) for lib_id in holders)
                    for episode, holders in held[tmdb_id].items()
                }
                told += await _catch_up(db, tmdb_id, since, reading, marked)
    # Two passes at once would both write the first mark there is.
    await lock_until_commit(db, LOCK_FOLLOWED_SERIES)
    await set_setting(db, FOLLOWED_SERIES_READING_SETTING, json.dumps({lib_id: at.isoformat() for lib_id, at in readings.items()}))
    if told:
        logger.info("[FOLLOWS] %d follower(s) told about new episodes", told)
    return told


async def _catch_up(
    db: AsyncSession, tmdb_id: int, held: Mapping[Episode, datetime], reading: datetime, marked: MarkedTitles,
) -> int:
    """Have these episodes known, and the followers told about those that were not, in one commit.
    ``held``: by episode, since when what a member heard can be about it."""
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
    elif fresh := held.keys() - unpacked(state.known_episodes):
        told = await _tell(db, tmdb_id, {episode: held[episode] for episode in fresh}, reading, marked)
        state.known_episodes = packed(unpacked(state.known_episodes) | fresh)
    await db.commit()
    return told


async def _tell(
    db: AsyncSession, tmdb_id: int, episodes: Mapping[Episode, datetime], reading: datetime, marked: MarkedTitles,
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
    heard = await heard_from_requests(db, readers, tmdb_id, min(episodes.values()))
    alike: dict[tuple[str, int], list[int]] = {}
    for user_id in readers:
        count = sum(
            not any(asked.at >= since and asked.covers(*episode) for asked in heard[user_id])
            for episode, since in episodes.items()
        )
        if count:
            alike.setdefault((titles[user_id], count), []).append(user_id)
    told = 0
    for (title, count), user_ids in alike.items():
        told += await notifs.create_many(db, user_ids, NOTIF_FOLLOWED_SERIES, {
            "tmdb_id": tmdb_id, "media_type": TMDB_MEDIA_TV, "title": title, "count": count,
        })
    return told
