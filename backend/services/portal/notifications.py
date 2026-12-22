"""
Notifications service — universal bell for the Portal module.

Used by the events flow (invitation, accepted, declined, cancelled,
modified, removed) and by requests, tickets and lists (request_approved,
request_available, request_rejected, ticket_replied, …).

Writing a notification here is also what sends it to the person's phone or
browser: ``queue_for_devices`` is the single graft point of the push chain, and
it keeps to the types wired for it.

It is the gate as well: a reader who turned a situation off gets no row and no
message for it, the choice being read once per notification
(``services.portal.notification_prefs``).
"""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from core.pagination import build_cursor_response, decode_cursor
from models.portal.event import MKNotification
from services.portal.media_title_localize import localize_titles
from services.portal.notification_prefs import readers_of
from services.portal.push import queue_for_devices

logger = logging.getLogger("mediakeeper.portal.notifications")

# Bell page size: show the latest 10, then "load more" pulls 10 older each time.
DEFAULT_PAGE_SIZE = 10

# Notifications are transient (event invites, request status). Keep ~6 months
# of history; the daily background purge drops anything older.
NOTIFICATION_RETENTION_DAYS = 180


async def create(
    db: AsyncSession,
    user_id: int,
    notif_type: str,
    payload: dict | None = None,
) -> MKNotification | None:
    """
    Push a new notification onto a user's bell. Returns the persisted
    row so callers can broadcast it via WebSocket if they want a
    realtime push as well, or ``None`` when this reader turned the
    situation off — then nothing is written and nothing is sent.
    """
    if not await readers_of(db, [user_id], notif_type):
        return None
    n = MKNotification(
        user_id=user_id,
        type=notif_type,
        payload=payload or {},
        read=False,
    )
    db.add(n)
    await db.flush()
    # Reaches the phones once this transaction commits; a no-op for a type no
    # device is told about.
    queue_for_devices(db, user_id, notif_type, payload or {})
    return n


async def create_many(
    db: AsyncSession,
    user_ids: list[int],
    notif_type: str,
    payload: dict | None = None,
) -> int:
    """Bulk insert. Used for public events that notify everyone.

    Returns how many rows were written: the readers who turned the situation
    off are left out, so the count can be lower than the list handed over.
    """
    if not user_ids:
        return 0
    user_ids = await readers_of(db, user_ids, notif_type)
    if not user_ids:
        return 0
    rows = [
        MKNotification(
            user_id=uid,
            type=notif_type,
            payload=payload or {},
            read=False,
        )
        for uid in user_ids
    ]
    db.add_all(rows)
    await db.flush()
    for uid in user_ids:
        queue_for_devices(db, uid, notif_type, payload or {})
    return len(rows)


@asynccontextmanager
async def best_effort(db: AsyncSession, news_of: str) -> AsyncIterator[None]:
    """Write a notification alongside an action that matters more than it does.

    ``news_of`` says in plain words what the notification is about, for the log.

    The notification rides on the transaction of the action, so it goes out
    with it and never without it. Whatever breaks inside is logged and undone
    alone, behind a savepoint: the caller commits as if nothing had happened.
    """
    # The caller's own writes go first: a refusal of theirs is theirs to see.
    await db.flush()
    try:
        async with db.begin_nested():
            yield
    except Exception as exc:
        logger.error("[NOTIF] The news of %s could not be written: %s", news_of, exc)


async def told_since(db: AsyncSession, user_id: int, notif_type: str, since: datetime) -> bool:
    """Whether this account already heard about ``notif_type`` since ``since``."""
    return (
        await db.scalar(
            select(MKNotification.id)
            .where(
                MKNotification.user_id == user_id,
                MKNotification.type == notif_type,
                MKNotification.created_at >= since,
            )
            .limit(1)
        )
    ) is not None


async def list_for_user(
    db: AsyncSession,
    user_id: int,
    unread_only: bool = False,
    limit: int = DEFAULT_PAGE_SIZE,
    cursor: str | None = None,
    locale: str = "fr",
) -> dict:
    """Most recent first, keyset-paginated by id.

    Returns a cursor response (items + next_cursor + has_more + total) so the
    bell can append older notifications via "load more". Ordering by ``id`` is
    newest-first since the PK auto-increments with ``created_at``.
    """
    filters = [MKNotification.user_id == user_id]
    if unread_only:
        filters.append(MKNotification.read.is_(False))

    total = int(
        (await db.execute(select(func.count(MKNotification.id)).where(*filters))).scalar() or 0
    )

    q = select(MKNotification).where(*filters)
    decoded = decode_cursor(cursor) if cursor else None
    if decoded and decoded.get("id") is not None:
        q = q.where(MKNotification.id < decoded["id"])
    q = q.order_by(MKNotification.id.desc()).limit(limit)
    rows = (await db.execute(q)).scalars().all()

    items = [
        {
            "id": r.id,
            "type": r.type,
            "payload": r.payload or {},
            "read": r.read,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
    # Media notifications (request_*/ticket_*) freeze the title in the author's
    # language at creation; re-resolve it to the reader's locale here. The
    # helper is a no-op for the default locale and leaves non-media payloads
    # (events, chat, lists — no tmdb_id) untouched.
    localized = await localize_titles(
        db, [it["payload"] for it in items], locale, title_key="title"
    )
    for it, payload in zip(items, localized):
        it["payload"] = payload
    return build_cursor_response(items, total, limit, cursor_field="id")


async def count_unread(db: AsyncSession, user_id: int) -> int:
    res = await db.execute(
        select(func.count(MKNotification.id)).where(
            MKNotification.user_id == user_id,
            MKNotification.read.is_(False),
        )
    )
    return int(res.scalar() or 0)


async def mark_read(db: AsyncSession, user_id: int, notif_id: int) -> bool:
    res = await db.execute(
        update(MKNotification)
        .where(
            MKNotification.id == notif_id,
            MKNotification.user_id == user_id,
        )
        .values(read=True)
    )
    return res.rowcount > 0


async def mark_all_read(db: AsyncSession, user_id: int) -> int:
    res = await db.execute(
        update(MKNotification)
        .where(
            MKNotification.user_id == user_id,
            MKNotification.read.is_(False),
        )
        .values(read=True)
    )
    return res.rowcount or 0


async def delete_old(db: AsyncSession, older_than_days: int = NOTIFICATION_RETENTION_DAYS) -> int:
    """House-keeping helper for the daily purge loop — drops stale notifs."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)
    res = await db.execute(
        delete(MKNotification).where(MKNotification.created_at < cutoff)
    )
    return res.rowcount or 0
