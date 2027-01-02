"""Who saw a news, opened it and reacted to it: the administrators alone read this module, which names
the members, those who hide from the public statistics included."""
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.news_activity import AUDIENCE_PER_PAGE, NEWS_NOT_FOUND, NewsAudience
from core.datetimes import assume_utc
from models.portal.news import News, NewsActivity
from models.portal.profile import UserProfile
from models.user import User
from services.portal._display_name import public_display_name
from services.portal._gdpr_profile import iso
from services.portal.news_activity import NewsRefused

# What puts a member in each list, which also gives its order: the latest first.
_MOMENT_OF = {
    "seen": NewsActivity.seen_at,
    "opened": NewsActivity.last_opened_at,
    "reacted": NewsActivity.reacted_at,
}


async def with_stats(db: AsyncSession, items: list[dict]) -> list[dict]:
    """Each news with its numbers: ``seen``, ``opened`` and ``reactions`` count members, ``opens``
    every opening."""
    stats = {item["id"]: {"seen": 0, "opened": 0, "opens": 0, "reactions": {}} for item in items}
    rows = await db.execute(
        select(
            NewsActivity.news_id, NewsActivity.reaction,
            func.count(), func.count(NewsActivity.first_opened_at), func.sum(NewsActivity.opens),
        )
        .where(NewsActivity.news_id.in_(list(stats))).group_by(NewsActivity.news_id, NewsActivity.reaction)
    )
    for news_id, reaction, seen, opened, opens in rows:
        of_news = stats[news_id]
        of_news["seen"] += seen
        of_news["opened"] += opened
        of_news["opens"] += opens
        if reaction:
            of_news["reactions"][reaction] = seen
    return [{**item, "stats": stats[item["id"]]} for item in items]


async def list_audience(db: AsyncSession, news_id: int, show: NewsAudience, *, page: int, lang: str) -> dict:
    """The members behind one of these numbers, a page at a time, with the numbers as they are now. A
    deleted account still counts, without its names."""
    if await db.scalar(select(News.id).where(News.id == news_id)) is None:
        raise NewsRefused(NEWS_NOT_FOUND)
    moment = _MOMENT_OF[show]
    there = (NewsActivity.news_id == news_id, moment.is_not(None))
    total = await db.scalar(select(func.count(NewsActivity.id)).where(*there))
    rows = await db.execute(
        select(NewsActivity, User.username, UserProfile)
        .join(User, User.id == NewsActivity.user_id)
        .outerjoin(UserProfile, UserProfile.user_id == NewsActivity.user_id)
        .where(*there).order_by(moment.desc(), NewsActivity.id.desc())
        .offset((page - 1) * AUDIENCE_PER_PAGE).limit(AUDIENCE_PER_PAGE)
    )
    items = [_line(one, username, profile, lang) for one, username, profile in rows]
    [counted] = await with_stats(db, [{"id": news_id}])
    return {"total": total, "items": items, "stats": counted["stats"]}


def _line(one: NewsActivity, username: str | None, profile: UserProfile | None, lang: str) -> dict:
    if profile is None or profile.deleted_at is not None:
        name = username = None
    else:
        name = public_display_name(profile.display_name, profile.display_name_must_set, one.user_id, lang)
    return {
        "name": name,
        "username": username,
        "seen_at": iso(assume_utc(one.seen_at)),
        "opens": one.opens,
        "first_opened_at": iso(assume_utc(one.first_opened_at)),
        "last_opened_at": iso(assume_utc(one.last_opened_at)),
        "reaction": one.reaction,
        "reacted_at": iso(assume_utc(one.reacted_at)),
    }
