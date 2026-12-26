"""Per-user activity feeds consumed by the drawer Activity / Trophies tabs.

Each helper returns a flat list, latest-first, capped at a sensible
default. The admin can dig deeper via the user-facing endpoints if
needed — these feeds are scoped to a quick overview.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from constants.xp_actions import POLL_ANSWERED_XP_ACTION
from core.datetimes import assume_utc
from core.pagination import build_cursor_response, decode_cursor
from services.instance_time import get_instance_zone
from services.portal.achievement_defs import TIER_NAMES
from services.portal.achievements_rarity import rarity_name
from services.portal.achievements_required import (
    load_required_trophies,
    master_thresholds,
    threshold_of,
)
from services.portal.media_title_localize import localize_titles


async def list_user_trophies(db: AsyncSession, user_id: int) -> dict[str, Any]:
    """Return unlocked + in-progress trophies for a user.

    Includes tier, rarity label and ``xp_reward`` so the admin drawer can
    surface "what did this trophy actually grant?" without an extra
    round-trip to the achievement catalogue.
    """
    from models.portal.achievement import Achievement, UserAchievement

    rows = (await db.execute(
        select(UserAchievement, Achievement)
        .join(Achievement, Achievement.id == UserAchievement.achievement_id)
        .where(UserAchievement.user_id == user_id)
        .order_by(desc(UserAchievement.unlocked), desc(UserAchievement.unlocked_at).nulls_last())
    )).all()

    thresholds = master_thresholds(await load_required_trophies(db, user_id))
    unlocked: list[dict[str, Any]] = []
    in_progress: list[dict[str, Any]] = []
    for ua, ach in rows:
        threshold = threshold_of(ach, thresholds)
        item = {
            "id": ach.id,
            "name_key": ach.name_key,
            "icon": ach.icon,
            "category": ach.category,
            "progress": min(ua.progress, threshold),
            "threshold": threshold,
            "tier": ach.tier,
            "tier_name": TIER_NAMES.get(ach.tier, "bronze"),
            "rarity": rarity_name(ach.tier),
            "xp_reward": ach.xp_reward,
            "secret": bool(ach.secret),
            "unlocked_at": ua.unlocked_at.isoformat() if ua.unlocked_at else None,
        }
        if ua.unlocked:
            unlocked.append(item)
        elif ua.progress > 0:
            in_progress.append(item)
    return {
        "unlocked": unlocked,
        "in_progress": in_progress,
        "unlocked_count": len(unlocked),
        "in_progress_count": len(in_progress),
    }


async def list_user_xp_ledger(
    db: AsyncSession, user_id: int, *, limit: int = 100, cursor: str | None = None
) -> dict[str, Any]:
    """Latest-first XP grants for a user, by date then id.

    Rows can be written after their date (watch catch-up, recalculation), so
    the id alone is not the date order. The cursor keeps the last id. An answer to a poll keeps no
    hour: its day alone is given, on the clock of the instance.
    """
    from models.portal.xp_ledger import XpLedger

    total = int((await db.execute(
        select(func.count(XpLedger.id)).where(XpLedger.user_id == user_id)
    )).scalar() or 0)
    q = select(XpLedger).where(XpLedger.user_id == user_id)
    decoded = decode_cursor(cursor) if cursor else None
    if decoded and decoded.get("id") is not None:
        # Compare with the last row's stored date in SQL: SQLite keeps dates as
        # text, and a bound datetime may not be written the same way.
        last = aliased(XpLedger)
        last_at = select(last.created_at).where(last.id == decoded["id"]).scalar_subquery()
        q = q.where(or_(
            XpLedger.created_at < last_at,
            and_(XpLedger.created_at == last_at, XpLedger.id < decoded["id"]),
        ))
    rows = (await db.execute(
        q.order_by(XpLedger.created_at.desc(), XpLedger.id.desc()).limit(limit)
    )).scalars().all()
    zone = await get_instance_zone(db)

    def dated(row: XpLedger) -> str | None:
        written = assume_utc(row.created_at)
        if written and row.action == POLL_ANSWERED_XP_ACTION:
            return written.astimezone(zone).date().isoformat()
        return row.created_at.isoformat() if row.created_at else None

    items = [
        {
            "id": r.id,
            "action": r.action,
            "reference": r.reference,
            "xp": r.xp,
            "created_at": dated(r),
        }
        for r in rows
    ]
    return build_cursor_response(items, total, limit, cursor_field="id")


async def list_user_requests(
    db: AsyncSession, user_id: int, *, limit: int = 100, cursor: str | None = None,
    locale: str = "fr",
) -> dict[str, Any]:
    """Latest-first media requests for a user (title + status only)."""
    from models.portal.request import MediaRequest

    total = int((await db.execute(
        select(func.count(MediaRequest.id)).where(MediaRequest.user_id == user_id)
    )).scalar() or 0)
    q = select(MediaRequest).where(MediaRequest.user_id == user_id)
    decoded = decode_cursor(cursor) if cursor else None
    if decoded and decoded.get("id") is not None:
        q = q.where(MediaRequest.id < decoded["id"])
    rows = (await db.execute(
        q.order_by(MediaRequest.id.desc()).limit(limit)
    )).scalars().all()
    items = [
        {
            "id": r.id,
            "title": r.title,
            "year": r.year,
            "media_type": r.media_type,
            "status": r.status,
            "tmdb_id": r.tmdb_id,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
    items = await localize_titles(db, items, locale)
    return build_cursor_response(items, total, limit, cursor_field="id")


async def list_user_tickets(
    db: AsyncSession, user_id: int, *, limit: int = 100, cursor: str | None = None,
    locale: str = "fr",
) -> dict[str, Any]:
    """Latest-first problem tickets for a user (title + state only)."""
    from models.portal.ticket import Ticket

    total = int((await db.execute(
        select(func.count(Ticket.id)).where(Ticket.user_id == user_id)
    )).scalar() or 0)
    q = select(Ticket).where(Ticket.user_id == user_id)
    decoded = decode_cursor(cursor) if cursor else None
    if decoded and decoded.get("id") is not None:
        q = q.where(Ticket.id < decoded["id"])
    rows = (await db.execute(
        q.order_by(Ticket.id.desc()).limit(limit)
    )).scalars().all()
    items = [
        {
            "id": r.id,
            "tmdb_id": r.tmdb_id,
            "title": r.media_title,
            "media_type": r.media_type,
            "issue_type": r.issue_type,
            "priority": r.priority,
            "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
    items = await localize_titles(db, items, locale)
    return build_cursor_response(items, total, limit, cursor_field="id")
