"""The films a member waits for."""
from datetime import UTC, date, datetime, time

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.follows import ERR_ALREADY_IN_LIBRARY, ERR_ALREADY_RELEASED
from constants.tmdb_media import TMDB_MEDIA_MOVIE
from core.datetimes import to_utc
from models.portal.social import ReleaseReminder
from services.portal.emby_index import is_available_on_emby
from services.portal.release_day import instance_today

from ._pages import page_of
from ._title import FollowRefused, is_followed, read_title, snapshot

FILMS = ReleaseReminder.media_type == TMDB_MEDIA_MOVIE


def stored_day(day: date | None) -> datetime | None:
    """A day as ``ReleaseReminder.release_date`` holds it."""
    return datetime.combine(day, time(), tzinfo=UTC) if day else None


async def remind_of_release(
    db: AsyncSession, user_id: int, tmdb_id: int, *, locale: str, hide_adult: bool,
) -> None:
    """``FollowRefused`` when the title cannot be kept: a film already out, or already here, is
    not one to wait for."""
    if await is_followed(db, user_id, TMDB_MEDIA_MOVIE, tmdb_id):
        return
    if await is_available_on_emby(db, tmdb_id, TMDB_MEDIA_MOVIE):
        raise FollowRefused(ERR_ALREADY_IN_LIBRARY)
    details = await read_title(
        db, user_id, TMDB_MEDIA_MOVIE, tmdb_id, locale=locale, hide_adult=hide_adult,
    )
    if not details["to_come"]:
        raise FollowRefused(ERR_ALREADY_RELEASED)
    day = details["release_day"]
    reminder = ReleaseReminder(
        user_id=user_id, tmdb_id=tmdb_id, media_type=TMDB_MEDIA_MOVIE, **snapshot(details),
        release_date=stored_day(date.fromisoformat(day) if day else None),
        checked_on=await instance_today(db),
    )
    try:
        async with db.begin_nested():
            db.add(reminder)
    except IntegrityError:  # noqa: S110 -- a double click, its twin came first
        pass
    await db.commit()


async def stop_reminding(db: AsyncSession, user_id: int, tmdb_id: int) -> None:
    await db.execute(
        delete(ReleaseReminder).where(
            ReleaseReminder.user_id == user_id, ReleaseReminder.tmdb_id == tmdb_id, FILMS,
        )
    )
    await db.commit()


async def list_reminders(
    db: AsyncSession, user_id: int, cursor: str | None, *, locale: str, hide_adult: bool,
) -> dict:
    """A page, in the order they come out, then those nobody knows the date of, then those that came
    out and never landed: years of them would hide the next one."""
    today = await instance_today(db)
    reminders = await db.scalars(select(ReleaseReminder).where(ReleaseReminder.user_id == user_id, FILMS))
    kept = [_shown(reminder, today) for reminder in reminders]
    return await page_of(db, kept, cursor, locale=locale, hide_adult=hide_adult)


def _shown(reminder: ReleaseReminder, today: date) -> dict:
    out = to_utc(reminder.release_date)
    day = out.date() if out else None
    date_shown = day.isoformat() if day else None
    return {
        "tmdb_id": reminder.tmdb_id, "media_type": TMDB_MEDIA_MOVIE,
        "title": reminder.title or "", "poster_url": reminder.poster_url,
        "release_date": date_shown,
        "is_out": bool(day and day <= today),
        "adult": reminder.is_adult,
        "place": [reminder.notified, date_shown is None, date_shown or "", reminder.id],
    }
