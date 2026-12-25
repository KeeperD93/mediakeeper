"""The series a member follows."""
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.tmdb_media import TMDB_MEDIA_TV
from models.portal.follow import SeriesFollow

from ._episodes import account_for
from ._pages import page_of
from ._title import is_followed, read_title, snapshot


async def follow_series(
    db: AsyncSession, user_id: int, tmdb_id: int, *, locale: str, hide_adult: bool,
) -> None:
    """Following twice changes nothing. ``FollowRefused`` when the title cannot be kept."""
    if await is_followed(db, user_id, TMDB_MEDIA_TV, tmdb_id):
        return
    details = await read_title(
        db, user_id, TMDB_MEDIA_TV, tmdb_id, locale=locale, hide_adult=hide_adult,
    )
    await account_for(db, tmdb_id)
    try:
        async with db.begin_nested():
            db.add(SeriesFollow(user_id=user_id, tmdb_id=tmdb_id, **snapshot(details)))
    except IntegrityError:  # noqa: S110 -- a double click, its twin came first
        pass
    await db.commit()


async def unfollow_series(db: AsyncSession, user_id: int, tmdb_id: int) -> None:
    await db.execute(
        delete(SeriesFollow).where(SeriesFollow.user_id == user_id, SeriesFollow.tmdb_id == tmdb_id)
    )
    await db.commit()


async def list_followed_series(
    db: AsyncSession, user_id: int, cursor: str | None, *, locale: str, hide_adult: bool,
) -> dict:
    """A page, the last one followed first."""
    follows = await db.scalars(select(SeriesFollow).where(SeriesFollow.user_id == user_id))
    kept = [
        {
            "tmdb_id": follow.tmdb_id, "media_type": TMDB_MEDIA_TV,
            "title": follow.title, "poster_url": follow.poster_url,
            "adult": follow.is_adult, "place": [-follow.id],
        }
        for follow in follows
    ]
    return await page_of(db, kept, cursor, locale=locale, hide_adult=hide_adult)
