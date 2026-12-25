"""What both kinds have in common: the title as TMDB gives it, and who may keep it."""
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.follows import (
    ERR_ADULT_HIDDEN,
    ERR_TITLE_UNAVAILABLE,
    ERR_TOO_MANY_FOLLOWED,
    MAX_FOLLOWED_PER_MEMBER,
)
from constants.tmdb_media import TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV
from core.errors import CodedError
from models.base import storable
from models.portal.follow import SeriesFollow
from models.portal.social import ReleaseReminder
from services.portal.admin_settings import HIDE_GENRELESS_SETTING, get_portal_flag
from services.portal.adult_filter import drop_adult
from services.portal.adult_marks_cache import confirmed_marks
from services.portal.discover_details import get_full_details
from services.portal.image_urls import safe_image_url
from services.portal.media_title_localize import localize_titles


class FollowRefused(CodedError):
    """A title this member cannot keep."""


_KEPT_IN = {TMDB_MEDIA_TV: SeriesFollow, TMDB_MEDIA_MOVIE: ReleaseReminder}


def _theirs(user_id: int, media_type: str) -> list:
    """The clauses that single out what a member keeps of this kind."""
    if media_type == TMDB_MEDIA_TV:
        return [SeriesFollow.user_id == user_id]
    # Older versions could take a reminder for a series, which nothing offered nor showed.
    return [ReleaseReminder.user_id == user_id, ReleaseReminder.media_type == TMDB_MEDIA_MOVIE]


async def is_followed(db: AsyncSession, user_id: int, media_type: str, tmdb_id: int) -> bool:
    """Whether this member follows this series, or waits for this film."""
    kept = _KEPT_IN[media_type]
    return await db.scalar(
        select(kept.id).where(*_theirs(user_id, media_type), kept.tmdb_id == tmdb_id)
    ) is not None


async def read_title(
    db: AsyncSession, user_id: int, media_type: str, tmdb_id: int, *, locale: str, hide_adult: bool,
) -> dict:
    """What TMDB says of a title this member wants to keep.

    Asked of TMDB, never of the browser, and judged as the page of the title is.
    """
    kept = (await db.execute(select(func.count(_KEPT_IN[media_type].id)).where(*_theirs(user_id, media_type)))).scalar_one()
    if kept >= MAX_FOLLOWED_PER_MEMBER:
        raise FollowRefused(ERR_TOO_MANY_FOLLOWED)
    details = await get_full_details(
        db, media_type, tmdb_id, language=locale,
        hide_genreless=await get_portal_flag(db, HIDE_GENRELESS_SETTING),
    )
    if not details or not details["title"]:
        raise FollowRefused(ERR_TITLE_UNAVAILABLE)
    if details["is_adult"] and hide_adult:
        raise FollowRefused(ERR_ADULT_HIDDEN)
    return details


def snapshot(details: dict) -> dict:
    """What is kept of the title, to show it without asking TMDB again."""
    return {
        "title": storable(details["title"], 500),
        "poster_url": safe_image_url(details.get("poster")),
    }


async def shown_to(
    db: AsyncSession, items: list[dict], *, locale: str, hide_adult: bool,
) -> list[dict]:
    """These titles in the language of the reader, without those an administrator marked as adult
    since, when the reader hides them."""
    visible = drop_adult(items, hide_adult, marked=await confirmed_marks(db), hide_genreless=False)
    return await localize_titles(db, visible, locale)
