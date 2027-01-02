"""What the members do with the news: see one, open it, react to it.

One row a member and a news, so one smiley each. Nothing here names anybody: who did what is for the
administrators (``services.portal.news_audience``).
"""
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from constants.news_activity import (
    NEWS_NOT_FOUND,
    NEWS_OPENING_GAP_SECONDS,
    NEWS_OVER,
    NEWS_REACTIONS_OFF,
)
from core.database import insert_into
from core.datetimes import assume_utc
from core.errors import CodedError
from core.pagination import build_cursor_response, decode_cursor
from models.portal.news import News, NewsActivity
from services.portal._gdpr_profile import iso
from services.portal.news import as_members_read, live_at, started_at


class NewsRefused(CodedError):
    """``code`` is safe to send to the client. The rows held are given back by the caller's rollback."""


async def _hold(db: AsyncSession, news_id: int, now: datetime) -> tuple[bool, bool]:
    """Keep a news as it is until the transaction ends: neither deleted nor cut meanwhile. Returns
    whether it is over, and whether it takes reactions."""
    news = (await db.execute(
        select(News.end_at, News.reactions_enabled).where(News.id == news_id, started_at(now)).with_for_update(read=True)
    )).one_or_none()
    if news is None:
        raise NewsRefused(NEWS_NOT_FOUND)
    end_at = assume_utc(news.end_at)
    return end_at is not None and end_at <= now, news.reactions_enabled


async def _see(db: AsyncSession, news_ids: Sequence[int], user_id: int, now: datetime) -> None:
    await db.execute(
        insert_into(db, NewsActivity)
        .values([{"news_id": one, "user_id": user_id, "seen_at": now, "opens": 0} for one in news_ids])
        .on_conflict_do_nothing(index_elements=["news_id", "user_id"])
    )


def _change(news_id: int, user_id: int):
    return (
        update(NewsActivity).where(NewsActivity.news_id == news_id, NewsActivity.user_id == user_id)
        .execution_options(synchronize_session=False)
    )


async def note_seen(db: AsyncSession, news_ids: list[int], user_id: int) -> None:
    """Their titles were on screen. One that is gone, or not out yet, is left out without a word."""
    now = datetime.now(UTC)
    # In one order, whatever the page: two windows opened together never wait for each other.
    out = (await db.scalars(
        select(News.id).where(News.id.in_(news_ids), started_at(now)).order_by(News.id).with_for_update(read=True)
    )).all()
    if out:
        await _see(db, out, user_id, now)
    await db.commit()


async def note_opened(db: AsyncSession, news_id: int, user_id: int) -> None:
    """Unfolded, over or not: the history shows the news that are over too."""
    now = datetime.now(UTC)
    await _hold(db, news_id, now)
    await _see(db, [news_id], user_id, now)
    # Compared by the database: of two openings at the same moment, the second finds the first.
    last = NewsActivity.last_opened_at
    await db.execute(
        _change(news_id, user_id).where(or_(last.is_(None), last <= now - timedelta(seconds=NEWS_OPENING_GAP_SECONDS)))
        .values(
            opens=NewsActivity.opens + 1,
            first_opened_at=func.coalesce(NewsActivity.first_opened_at, now),
            last_opened_at=now,
        )
    )
    await db.commit()


async def react(db: AsyncSession, news_id: int, user_id: int, reaction: str | None) -> dict:
    """The smiley the member now has on a news, or none: what is asked is where to end, so that the
    same click sent twice changes nothing. Returns what they then see."""
    now = datetime.now(UTC)
    is_over, takes_reactions = await _hold(db, news_id, now)
    if is_over:
        raise NewsRefused(NEWS_OVER)
    if not takes_reactions:
        raise NewsRefused(NEWS_REACTIONS_OFF)
    await _see(db, [news_id], user_id, now)
    await db.execute(
        _change(news_id, user_id).where(NewsActivity.reaction.is_distinct_from(reaction))
        .values(reaction=reaction, reacted_at=now if reaction else None)
    )
    await db.commit()
    return (await _reactions(db, user_id, [news_id]))[news_id]


async def _reactions(db: AsyncSession, user_id: int, news_ids: list[int]) -> dict[int, dict]:
    """How many of each smiley, and the one of this member. Without a name."""
    shown = {news_id: {"counts": {}, "mine": None} for news_id in news_ids}
    rows = await db.execute(
        select(
            NewsActivity.news_id, NewsActivity.reaction, func.count(),
            func.max(case((NewsActivity.user_id == user_id, 1), else_=0)),
        )
        .where(NewsActivity.news_id.in_(news_ids), NewsActivity.reaction.is_not(None))
        .group_by(NewsActivity.news_id, NewsActivity.reaction)
    )
    for news_id, reaction, count, is_mine in rows:
        shown[news_id]["counts"][reaction] = count
        if is_mine:
            shown[news_id]["mine"] = reaction
    return shown


async def with_reactions(db: AsyncSession, user_id: int, items: list[dict], kept: ColumnElement[bool]) -> list[dict]:
    """News read a while ago, each with its reactions of now: nothing where they are cut. Those that
    ``kept`` lets go of since, or that were deleted, are left out."""
    if not items:
        return []
    rows = await db.execute(
        select(News.id, News.reactions_enabled).where(News.id.in_([item["id"] for item in items]), kept)
    )
    takes_reactions = {news_id: on for news_id, on in rows}
    shown = await _reactions(db, user_id, [news_id for news_id, on in takes_reactions.items() if on])
    return [{**item, "reactions": shown.get(item["id"])} for item in items if item["id"] in takes_reactions]


async def list_history(db: AsyncSession, user_id: int, cursor: str | None, limit: int) -> dict:
    """Every news that came out, the latest first: what a member may read again. ``live``: still on show,
    so that it still takes reactions."""
    now = datetime.now(UTC)
    out = started_at(now)
    query = select(News, live_at(now)).where(out).order_by(News.id.desc()).limit(limit)
    if cursor and (after := (decode_cursor(cursor) or {}).get("id")):
        query = query.where(News.id < after)
    total = await db.scalar(select(func.count(News.id)).where(out))
    items = [{**as_members_read(news), "live": bool(is_live)} for news, is_live in await db.execute(query)]
    return build_cursor_response(await with_reactions(db, user_id, items, out), total or 0, limit)


async def export_activity(db: AsyncSession, user_id: int) -> list[dict]:
    """What a member takes away of it, in the export of their data."""
    rows = await db.execute(
        select(NewsActivity, News.title).join(News, News.id == NewsActivity.news_id)
        .where(NewsActivity.user_id == user_id).order_by(NewsActivity.news_id)
    )
    return [
        {
            "news_id": one.news_id,
            "title": title,
            "seen_at": iso(one.seen_at),
            "times_opened": one.opens,
            "first_opened_at": iso(one.first_opened_at),
            "last_opened_at": iso(one.last_opened_at),
            "reaction": one.reaction,
            "reacted_at": iso(one.reacted_at),
        }
        for one, title in rows
    ]
