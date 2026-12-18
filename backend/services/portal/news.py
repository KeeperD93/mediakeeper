"""News and announcements system."""
import logging
from datetime import UTC, datetime
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.portal_content import INVALID_IMAGE_URL, START_AT_MUST_PRECEDE_END_AT
from models.portal.news import News, NewsRead
from core.errors import CodedError
from core.pagination import decode_cursor, build_cursor_response
from services.instance_time import to_local
from services.portal import strip_tags_and_trim
from services.portal.image_urls import safe_image_url

logger = logging.getLogger("mediakeeper.portal.news")


class NewsInputError(CodedError, ValueError):
    """A rejected admin input; ``code`` is safe to send to the client."""


def _as_utc(value: datetime) -> datetime:
    """A time without a zone is read as UTC, so it compares with one that has a zone."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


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
    if start_at is not None and end_at is not None and _as_utc(start_at) >= _as_utc(end_at):
        raise NewsInputError(START_AT_MUST_PRECEDE_END_AT)


def _active_window_clause(now):
    """SQLAlchemy clause keeping rows that overlap ``now``."""
    return (
        ((News.start_at.is_(None)) | (News.start_at <= now))
        & ((News.end_at.is_(None)) | (News.end_at > now))
    )


async def create_news(db: AsyncSession, author_id: int, data: dict) -> dict:
    start_at = data.get("start_at")
    end_at = data.get("end_at")
    _validate_window(start_at, end_at)
    article = News(
        author_id=author_id,
        title=strip_tags_and_trim(data["title"], 300),
        content=strip_tags_and_trim(data["content"], 10000),
        image_url=_clean_image_url(data.get("image_url")),
        type=data.get("type", "announcement"),
        pinned=data.get("pinned", False),
        notify_discord=data.get("notify_discord", False),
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
) -> dict:
    query = select(News).order_by(News.pinned.desc(), News.id.desc())
    count_q = select(func.count(News.id))

    if respect_schedule:
        now = datetime.now(UTC)
        active = _active_window_clause(now)
        query = query.where(active)
        count_q = count_q.where(active)

    cursor_data = decode_cursor(cursor)
    if cursor_data and cursor_data.get("id"):
        query = query.where(News.id < cursor_data["id"])

    total = (await db.execute(count_q)).scalar() or 0
    items = [_serialize(n) for n in (await db.execute(query.limit(limit))).scalars().all()]
    return build_cursor_response(items, total, limit)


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
        .where(_active_window_clause(now))
        .order_by(News.pinned.desc(), News.id.desc())
        .limit(10)
    )
    return [_serialize(n) for n in result.scalars().all()]


async def list_active_for_user(db: AsyncSession, user_id: int, *, limit: int) -> list[dict]:
    """Live news, pinned first then newest; ``is_new`` until the user has a read row."""
    rows = await db.execute(
        select(News, NewsRead.id)
        .outerjoin(NewsRead, (NewsRead.news_id == News.id) & (NewsRead.user_id == user_id))
        .where(_active_window_clause(datetime.now(UTC)))
        .order_by(News.pinned.desc(), News.id.desc())
        .limit(limit)
    )
    return [
        {
            "id": n.id,
            "title": n.title,
            "content": n.content,
            "image_url": n.image_url,
            "type": n.type,
            "pinned": n.pinned,
            "created_at": to_local(n.created_at, UTC).isoformat() if n.created_at else None,
            "is_new": read_id is None,
        }
        for n, read_id in rows.all()
    ]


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
    # Checked before the first assignment, so a refused address leaves the row as it was.
    if "image_url" in data:
        data = {**data, "image_url": _clean_image_url(data["image_url"])}
    for key in (
        "title", "content", "image_url", "type", "pinned",
        "notify_discord", "start_at", "end_at",
    ):
        if key in data:
            val = data[key]
            if key in ("title", "content") and isinstance(val, str):
                val = strip_tags_and_trim(val, 10000 if key == "content" else 300)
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
        "content": n.content,
        "image_url": n.image_url,
        "type": n.type,
        "pinned": n.pinned,
        "start_at": n.start_at.isoformat() if n.start_at else None,
        "end_at": n.end_at.isoformat() if n.end_at else None,
        "created_at": n.created_at.isoformat() if n.created_at else None,
        "updated_at": n.updated_at.isoformat() if n.updated_at else None,
    }
