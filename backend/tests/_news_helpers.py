"""News, and what members do with them."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.news import News, NewsActivity
from tests._portal_profile_helpers import PORTAL_COOKIE, portal_token

NEWS = "/api/portal/news"


async def add_news(db: AsyncSession, title: str = "Test news", *, starts_in: timedelta | None = None,
                   ends_in: timedelta | None = None, **changes) -> int:
    now = datetime.now(UTC)
    # Booleans set on purpose: the SQLite test base reads a "false" server default as true.
    news = News(**{
        "title": title, "content": "<p>First.</p><p>Second.</p>", "type": "announcement", "pinned": False,
        "notify_discord": False, "start_at": starts_in and now + starts_in, "end_at": ends_in and now + ends_in,
    } | changes)
    db.add(news)
    await db.commit()
    return news.id


def signed_in(client, name: str):
    client.cookies.set(PORTAL_COOKIE, portal_token(name))
    return client


async def reacted(client, name: str, news_id: int, reaction: str | None) -> tuple[int, dict]:
    answer = await signed_in(client, name).put(f"{NEWS}/{news_id}/reaction", json={"reaction": reaction})
    return answer.status_code, answer.json()


async def seen(client, name: str, *news_ids: int) -> int:
    return (await signed_in(client, name).post(f"{NEWS}/seen", json={"news": news_ids})).status_code


async def activity(db: AsyncSession, news_id: int) -> list[NewsActivity]:
    return list(await db.scalars(
        select(NewsActivity).where(NewsActivity.news_id == news_id).order_by(NewsActivity.user_id)
        .execution_options(populate_existing=True)
    ))
