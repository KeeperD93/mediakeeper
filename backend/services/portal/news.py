"""News and announcements system."""
import logging
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, Select, and_, func, not_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.portal_content import INVALID_IMAGE_URL, START_AT_MUST_PRECEDE_END_AT
from core.datetimes import assume_utc
from core.pagination import build_cursor_response, decode_cursor, encode_cursor
from models.portal.news import News, NewsRead
from services.instance_time import to_local
from services.portal import strip_tags_and_trim
from services.portal.image_urls import safe_image_url
from services.portal.news_content import NewsInputError, clean_content, content_html

logger = logging.getLogger("mediakeeper.portal.news")


def _clean_image_url(raw: str | None) -> str | None:
    """The address to store, or None when the field is left empty.

    An address the portal could not display is refused rather than stored:
    the browser only loads images from the hosts of the CSP whitelist, so
    anything else would be saved and then never shown.
    """
    if raw is None:
        return None
    if not raw.strip():
        return None
    safe = safe_image_url(raw)
    if safe is None:
        raise NewsInputError(INVALID_IMAGE_URL)
    return safe


def _validate_window(start_at, end_at) -> None:
    if start_at is not None and end_at is not None and assume_utc(start_at) >= assume_utc(end_at):
        raise NewsInputError(START_AT_MUST_PRECEDE_END_AT)


def started_at(now: datetime) -> ColumnElement[bool]:
    """The clause keeping the news that came out, those that are over included."""
    return News.start_at.is_(None) | (News.start_at <= now)


def live_at(now: datetime) -> ColumnElement[bool]:
    """The clause keeping the news on show at ``now``."""
    return started_at(now) & (News.end_at.is_(None) | (News.end_at > now))


async def create_news(db: AsyncSession, author_id: int, data: dict) -> dict:
    start_at = data.get("start_at")
    end_at = data.get("end_at")
    _validate_window(start_at, end_at)
    article = News(
        author_id=author_id,
        title=strip_tags_and_trim(data["title"], 300),
        content=clean_content(data["content"]),
        image_url=_clean_image_url(data.get("image_url")),
        type=data.get("type", "announcement"),
        pinned=data.get("pinned", False),
        notify_discord=data.get("notify_discord", False),
        reactions_enabled=data.get("reactions_enabled", True),
        start_at=start_at,
        end_at=end_at,
    )
    db.add(article)
    await db.commit()
    await db.refresh(article)
    logger.info("[NEWS] #%s created by user_id=%s", article.id, author_id)
    return {"success": True, "id": article.id}


async def list_news(
    db: AsyncSession,
    cursor: str | None = None,
    limit: int = 20,
    respect_schedule: bool = True,
    past: bool | None = None,
) -> dict:
    """A page of the news, the pinned ones first. ``past``: those that are over alone, the latest first,
    or all the others."""
    now = datetime.now(UTC)
    kept = [live_at(now)] if respect_schedule else []
    if past is not None:
        is_over = News.end_at.is_not(None) & (News.end_at <= now)
        kept.append(is_over if past else ~is_over)
    query = select(News).where(*kept)
    # Once over, a pinned news goes back among the others.
    query = query.order_by(News.id.desc()) if past else query.order_by(News.pinned.desc(), News.id.desc())

    after = decode_cursor(cursor, int_fields=("id", "pinned")) if cursor else None
    if after and after.get("id"):
        older = News.id < after["id"]
        if not past:
            # Where the last page ended in this very order: an old pinned news comes before a later one.
            unpinned = not_(News.pinned)
            older = or_(unpinned, older) if after.get("pinned") else and_(unpinned, older)
        query = query.where(older)

    total = await db.scalar(select(func.count(News.id)).where(*kept)) or 0
    items = [_serialize(n) for n in (await db.execute(query.limit(limit))).scalars().all()]
    page = build_cursor_response(items, total, limit)
    if page["next_cursor"]:
        page["next_cursor"] = encode_cursor({"id": items[-1]["id"], "pinned": int(items[-1]["pinned"])})
    return page


async def get_unread_news(db: AsyncSession, user_id: int) -> list[dict]:
    """Get news not yet dismissed by user (for login popup).

    Honours the scheduling window so a future-dated or expired post
    never surfaces in the WhatsNew overlay.
    """
    now = datetime.now(UTC)
    subq = (
        select(NewsRead.news_id)
        .where(NewsRead.user_id == user_id, NewsRead.dismissed == True)  # noqa: E712
    )
    result = await db.execute(
        select(News)
        .where(News.id.notin_(subq))
        .where(live_at(now))
        .order_by(News.pinned.desc(), News.id.desc())
        .limit(10)
    )
    return [_serialize(n) for n in result.scalars().all()]


def _live_for(user_id: int, *columns) -> Select:
    """Live news, each with what the user has read of it: new to them until it has a read row."""
    return (
        select(*columns)
        .select_from(News)
        .outerjoin(NewsRead, (NewsRead.news_id == News.id) & (NewsRead.user_id == user_id))
        .where(live_at(datetime.now(UTC)))
    )


async def count_new_for_user(db: AsyncSession, user_id: int) -> int:
    """How many live news are new to the user, their texts left alone."""
    return await db.scalar(_live_for(user_id, func.count(News.id)).where(NewsRead.id.is_(None))) or 0


async def list_active_for_user(db: AsyncSession, user_id: int, *, limit: int) -> list[dict]:
    """Live news, pinned first then newest, as the digest shows them."""
    rows = await db.execute(
        _live_for(user_id, News, NewsRead.id)
        .order_by(News.pinned.desc(), News.id.desc())
        .limit(limit)
    )
    return [{**as_members_read(n), "is_new": read_id is None} for n, read_id in rows.all()]


def as_members_read(n: News) -> dict:
    return {
        "id": n.id,
        "title": n.title,
        "content": content_html(n.content),
        "image_url": n.image_url,
        "type": n.type,
        "pinned": n.pinned,
        "created_at": to_local(n.created_at, UTC).isoformat() if n.created_at else None,
    }


async def _get_read(db: AsyncSession, news_id: int, user_id: int) -> NewsRead | None:
    return (await db.execute(
        select(NewsRead).where(NewsRead.news_id == news_id, NewsRead.user_id == user_id)
    )).scalar_one_or_none()


async def mark_news_read(
    db: AsyncSession, news_id: int, user_id: int, dismissed: bool = False
) -> dict:
    if await db.get(News, news_id) is None:
        return {"error": "not_found"}
    read = await _get_read(db, news_id, user_id)
    if read is None:
        try:
            async with db.begin_nested():
                db.add(NewsRead(news_id=news_id, user_id=user_id, dismissed=dismissed))
                await db.flush()
        except IntegrityError:
            # A concurrent first read won the unique race: update its row instead.
            read = await _get_read(db, news_id, user_id)
            if read is None:
                raise
    if read is not None:
        # Reading again never brings back a news the user already dismissed.
        read.dismissed = read.dismissed or dismissed
    await db.commit()
    return {"success": True}


async def update_news(db: AsyncSession, news_id: int, data: dict) -> dict:
    article = await db.get(News, news_id)
    if not article:
        return {"error": "not_found"}
    new_start = data["start_at"] if "start_at" in data else article.start_at
    new_end = data["end_at"] if "end_at" in data else article.end_at
    _validate_window(new_start, new_end)
    # Checked before the first assignment, so a refusal leaves the row as it was.
    if "image_url" in data:
        data = {**data, "image_url": _clean_image_url(data["image_url"])}
    if data.get("content") is not None:
        kept = clean_content(data["content"])
        # Saved untouched, a text from before the editor stays readable by the version it is from.
        if content_html(kept) == content_html(article.content):
            kept = article.content
        data = {**data, "content": kept}
    for key in (
        "title", "content", "image_url", "type", "pinned",
        "notify_discord", "reactions_enabled", "start_at", "end_at",
    ):
        if key in data:
            val = data[key]
            if key == "title" and isinstance(val, str):
                val = strip_tags_and_trim(val, 300)
            setattr(article, key, val)
    db.add(article)
    await db.commit()
    return {"success": True}


async def delete_news(db: AsyncSession, news_id: int) -> dict:
    article = await db.get(News, news_id)
    if not article:
        return {"error": "not_found"}
    await db.delete(article)
    await db.commit()
    logger.info("[NEWS] #%s deleted", news_id)
    return {"success": True}


def _serialize(n: News) -> dict:
    return {
        "id": n.id,
        "author_id": n.author_id,
        "title": n.title,
        "content": content_html(n.content),
        "image_url": n.image_url,
        "type": n.type,
        "pinned": n.pinned,
        "reactions_enabled": n.reactions_enabled,
        "counted_from_start": n.counted_from_start,
        "start_at": n.start_at.isoformat() if n.start_at else None,
        "end_at": n.end_at.isoformat() if n.end_at else None,
        "created_at": n.created_at.isoformat() if n.created_at else None,
        "updated_at": n.updated_at.isoformat() if n.updated_at else None,
    }
