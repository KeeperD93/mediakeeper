"""Tells whoever waits for a film that it came out, then that it is in the library."""
import logging
import time
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime
from operator import attrgetter
from typing import Final, cast

from sqlalchemy import Row, Select, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notification_timing import NOTICE_HOUR
from constants.notifications import NOTIF_AWAITED_FILM, NOTIF_REQUEST_AVAILABLE
from constants.requests import OPEN_REQUEST_STATUSES, REQUEST_AVAILABLE
from constants.tmdb_media import TMDB_MEDIA_MOVIE
from core.database import release_connection
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from models.portal.request import MediaRequest
from models.portal.social import ReleaseReminder
from services.instance_country import get_instance_country
from services.instance_time import get_instance_zone, to_local
from services.portal import notifications as notifs
from services.portal.adult_filter import MarkedTitles
from services.portal.adult_marks_cache import confirmed_marks
from services.portal.notification_prefs import readers_of
from services.portal.release_day import ask_for_dates, release_day
from services.tmdb import _get_tmdb_key

from ._readers import TitleKey, readers_among
from ._releases import FILMS, stored_day

logger = logging.getLogger("mediakeeper.portal.follows")

# Films TMDB is asked about in one pass: the next one goes on.
_FILMS_PER_PASS: Final[int] = 40
# As many in a row without an answer and TMDB is down: the next pass asks again.
_SILENCES_BEFORE_STOPPING: Final[int] = 3
# When it last did not answer about a film, which then waits behind the others: a few it never
# answers about would otherwise stop every pass before the rest.
_last_silence: Final[dict[int, float]] = {}

# What ``_tell`` reads of one.
_OF_A_REMINDER = (
    ReleaseReminder.id, ReleaseReminder.user_id, ReleaseReminder.tmdb_id, ReleaseReminder.title, ReleaseReminder.is_adult,
)


def _films_here(upto: int | None = None) -> Select:
    """The films of the library, those its index knew by its row ``upto``."""
    here = select(EmbyTmdbIndex.tmdb_id).where(EmbyTmdbIndex.media_type == TMDB_MEDIA_MOVIE)
    return here if upto is None else here.where(EmbyTmdbIndex.id <= upto)


async def announce_releases(db: AsyncSession) -> int:
    """Tell, once, that a film came out. Not before a decent hour, nor on a date TMDB did not
    confirm the same day: it can have moved since the reminder was made."""
    local = cast(datetime, to_local(datetime.now(UTC), await get_instance_zone(db)))
    if local.hour < NOTICE_HOUR:
        return 0
    today = local.date()
    marked = await confirmed_marks(db)
    await _ask_again(db, today)
    out = (await db.execute(
        update(ReleaseReminder)
        .where(
            FILMS, ReleaseReminder.notified.is_(False), ReleaseReminder.checked_on == today,
            ReleaseReminder.release_date <= stored_day(today),
            # One that landed already is told as such, which ends the reminder.
            ReleaseReminder.tmdb_id.not_in(_films_here()),
        )
        .values(notified=True)
        .returning(*_OF_A_REMINDER)
        .execution_options(synchronize_session=False)
    )).all()
    told = await _tell(db, out, marked)
    await db.commit()
    if told:
        logger.info("[FOLLOWS] %d reminder(s) told that the film came out", len(told))
    return len(told)


async def _tell(
    db: AsyncSession, reminders: Sequence[Row], marked: MarkedTitles, **more: bool,
) -> set[tuple[int, int]]:
    """Returns who was told of which film: a member can have turned the situation off."""
    waiting = defaultdict(list)
    for reminder in reminders:
        waiting[reminder.tmdb_id, reminder.title or ""].append(reminder.user_id)
    # As TMDB gave each of them last: one it had no genre for yet counted as adult.
    adult = {reminder.tmdb_id: reminder.is_adult for reminder in sorted(reminders, key=attrgetter("id"))}
    told = set()
    for (tmdb_id, title), user_ids in waiting.items():
        user_ids = await readers_among(db, user_ids, adult=adult[tmdb_id] or (tmdb_id, TMDB_MEDIA_MOVIE) in marked)
        user_ids = await readers_of(db, user_ids, NOTIF_AWAITED_FILM)
        await notifs.create_many(db, user_ids, NOTIF_AWAITED_FILM, {
            "tmdb_id": tmdb_id, "media_type": TMDB_MEDIA_MOVIE, "title": title, **more,
        })
        told.update((user_id, tmdb_id) for user_id in user_ids)
    return told


async def _ask_again(db: AsyncSession, today: date) -> None:
    """Ask TMDB for the dates it did not give today: the soonest first, then those it gave no answer
    about, the last one asked at the end."""
    soonest = func.min(ReleaseReminder.release_date)
    films = (await db.scalars(
        select(ReleaseReminder.tmdb_id)
        .where(
            FILMS, ReleaseReminder.notified.is_(False),
            or_(ReleaseReminder.checked_on.is_(None), ReleaseReminder.checked_on != today),
        )
        .group_by(ReleaseReminder.tmdb_id).order_by(soonest.is_(None), soonest, ReleaseReminder.tmdb_id)
    )).all()
    key = await _get_tmdb_key(db)
    if not films or not key:
        return
    country = await get_instance_country(db)
    silences = 0
    for tmdb_id in sorted(films, key=lambda film: _last_silence.get(film, 0))[:_FILMS_PER_PASS]:
        await release_connection(db)
        film = await ask_for_dates(key, tmdb_id)
        if film is None:
            _last_silence[tmdb_id] = time.monotonic()
            silences += 1
            if silences == _SILENCES_BEFORE_STOPPING:
                logger.warning("[FOLLOWS] release dates left for the next pass: TMDB does not answer")
                break
            continue
        silences = 0
        _last_silence.pop(tmdb_id, None)
        await db.execute(
            update(ReleaseReminder).where(FILMS, ReleaseReminder.tmdb_id == tmdb_id, ReleaseReminder.notified.is_(False))
            .values(release_date=stored_day(release_day(film, country)), checked_on=today)
            .execution_options(synchronize_session=False)
        )
    await db.commit()


async def tell_arrived_films(
    db: AsyncSession, upto: int, marked: MarkedTitles,
) -> tuple[int, dict[int, set[TitleKey]]]:
    """End the reminders of the films the library holds, and tell whoever made them.

    ``upto``: the last row of the index the caller has got to. Also returns, per member, the films
    they heard about, from here or from their own request, for nothing else to tell them again.
    The caller commits.
    """
    ended = (await db.execute(
        delete(ReleaseReminder).where(FILMS, ReleaseReminder.tmdb_id.in_(_films_here(upto)))
        .returning(*_OF_A_REMINDER)
        .execution_options(synchronize_session=False)
    )).all()
    heard: dict[int, set[TitleKey]] = defaultdict(set)
    if not ended:
        return 0, heard
    asked = await _told_by_their_request(db, ended)
    told = await _tell(
        db, [reminder for reminder in ended if (reminder.user_id, reminder.tmdb_id) not in asked], marked, in_library=True,
    )
    for user_id, tmdb_id in asked | told:
        heard[user_id].add((tmdb_id, TMDB_MEDIA_MOVIE))
    return len(told), heard


async def _told_by_their_request(db: AsyncSession, reminders: Sequence[Row]) -> set[tuple[int, int]]:
    """Of these, by member and film, those the member asked for: their request says it is there,
    or is about to."""
    requests = (await db.execute(
        select(MediaRequest.user_id, MediaRequest.tmdb_id).where(
            MediaRequest.media_type == TMDB_MEDIA_MOVIE,
            MediaRequest.tmdb_id.in_({reminder.tmdb_id for reminder in reminders}),
            MediaRequest.user_id.in_({reminder.user_id for reminder in reminders}),
            MediaRequest.status.in_((*OPEN_REQUEST_STATUSES, REQUEST_AVAILABLE)),
        )
    )).all()
    readers = set(await readers_of(db, [request.user_id for request in requests], NOTIF_REQUEST_AVAILABLE))
    return {(request.user_id, request.tmdb_id) for request in requests if request.user_id in readers}
