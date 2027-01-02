"""Snapshot helper for the GDPR opt-in export.

Lives in its own private module so ``gdpr.py`` stays under the 300-
line cap. The public entry point remains ``services.portal.gdpr.
_collect_full_user_data`` (re-exported there) — call sites and tests
do not import from this module directly.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.account_sign_in import AccountSignIn
from models.portal.achievement import Achievement, UserAchievement
from models.portal.adult_mark import AdultMark, AdultMarkReport
from models.portal.chat import ChatMessage
from models.portal.event import WatchPartyParticipant
from models.portal.finished_series import FinishedSeries
from models.portal.follow import SeriesFollow
from models.portal.login_history import UserLoginHistory
from models.portal.notification_settings import UserNotificationSettings
from models.portal.profile import UserProfile
from models.portal.request import MediaRequest
from models.portal.social import (
    ReleaseReminder,
    UserList,
    UserListItem,
    UserRating,
)
from models.security import SecurityAttempt
from models.user import User
from models.user_preferences import UserPreference
from services.account_lookup import spellings_of
from services.portal.news_activity import export_activity
from services.portal.polls import export_answers

from ._gdpr_profile import iso, profile_to_dict


async def collect_full_user_data(
    db: AsyncSession, user: User, profile: UserProfile,
) -> dict[str, Any]:
    """Snapshot the user's rows in the tables in scope. The archive's README
    says what is excluded on purpose and what is not exported yet."""
    uid = user.id
    out: dict[str, Any] = {
        "metadata": {
            "schema_version": 1,
            "user_id": uid,
            "username": user.username,
            "exported_at": datetime.now(timezone.utc).isoformat(),
        },
        "user_profile": profile_to_dict(profile),
    }

    pref = (await db.execute(
        select(UserPreference).where(UserPreference.user_id == uid)
    )).scalar_one_or_none()
    out["user_preferences"] = (
        {
            "preferences": pref.preferences,
            "dashboard_layout": pref.dashboard_layout,
            "updated_at": iso(pref.updated_at),
        }
        if pref else None
    )

    told = (await db.execute(
        select(UserNotificationSettings).where(UserNotificationSettings.user_id == uid)
    )).scalar_one_or_none()
    out["user_notification_settings"] = (
        {
            "situations": told.situations,
            "quiet_enabled": told.quiet_enabled,
            "quiet_from": told.quiet_from.isoformat(),
            "quiet_until": told.quiet_until.isoformat(),
            "summary_enabled": told.summary_enabled,
            "summary_at": told.summary_at.isoformat(),
            "summary_from": iso(told.summary_from),
            "summary_settled_at": iso(told.summary_settled_at),
            "updated_at": iso(told.updated_at),
        }
        if told else None
    )

    lists = (await db.execute(
        select(UserList).where(UserList.user_id == uid)
    )).scalars().all()
    list_ids = [lst.id for lst in lists]
    out["user_lists"] = [
        {
            "id": lst.id,
            "name": lst.name,
            "description": lst.description,
            "privacy": lst.privacy,
            "content_type": lst.content_type,
            "genres": lst.genres,
            "sort_order": lst.sort_order,
            "copy_count": lst.copy_count,
            "is_deleted": bool(lst.is_deleted),
            "created_at": iso(lst.created_at),
            "updated_at": iso(lst.updated_at),
        }
        for lst in lists
    ]

    items: list[UserListItem] = []
    if list_ids:
        items.extend((await db.execute(
            select(UserListItem).where(UserListItem.list_id.in_(list_ids))
        )).scalars().all())
    contrib_items = (await db.execute(
        select(UserListItem).where(UserListItem.added_by_user_id == uid)
    )).scalars().all()
    seen_ids = {i.id for i in items}
    for item in contrib_items:
        if item.id not in seen_ids:
            items.append(item)
    out["user_list_items"] = [
        {
            "id": item.id,
            "list_id": item.list_id,
            "tmdb_id": item.tmdb_id,
            "media_type": item.media_type,
            "title": item.title,
            "year": item.year,
            # Their own titles bear their number; the ones others put in, that of nobody.
            "added_by_user_id": uid if item.added_by_user_id == uid else None,
            "added_at": iso(item.added_at),
        }
        for item in items
    ]

    ratings = (await db.execute(
        select(UserRating).where(UserRating.user_id == uid)
    )).scalars().all()
    out["user_ratings"] = [
        {
            "id": r.id,
            "tmdb_id": r.tmdb_id,
            "media_type": r.media_type,
            "rating": r.rating,
            "review": r.review,
            "created_at": iso(r.created_at),
        }
        for r in ratings
    ]

    rows = (await db.execute(
        select(UserAchievement, Achievement)
        .join(Achievement, Achievement.id == UserAchievement.achievement_id)
        .where(UserAchievement.user_id == uid)
    )).all()
    out["user_achievements"] = [
        {
            "achievement_id": ua.achievement_id,
            "category": ach.category,
            "tier": ach.tier,
            "progress": ua.progress,
            "unlocked": bool(ua.unlocked),
            "unlocked_at": iso(ua.unlocked_at),
        }
        for ua, ach in rows
    ]

    out["finished_series"] = [
        {
            "series": one.series_name,
            "season": one.season_number or None,
            "episodes_watched": len(one.plays),
            "kept_at": iso(one.kept_at),
        }
        for one in await db.scalars(
            select(FinishedSeries).where(FinishedSeries.user_id == uid).order_by(FinishedSeries.id)
        )
    ]

    reminders = (await db.execute(
        select(ReleaseReminder).where(ReleaseReminder.user_id == uid)
    )).scalars().all()
    out["release_reminders"] = [
        {
            "id": r.id,
            "tmdb_id": r.tmdb_id,
            "media_type": r.media_type,
            "title": r.title,
            "release_date": iso(r.release_date),
            "notified": bool(r.notified),
        }
        for r in reminders
    ]

    out["series_follows"] = [
        {
            "id": follow.id,
            "tmdb_id": follow.tmdb_id,
            "title": follow.title,
            "created_at": iso(follow.created_at),
        }
        for follow in await db.scalars(
            select(SeriesFollow).where(SeriesFollow.user_id == uid).order_by(SeriesFollow.id)
        )
    ]

    msgs = (await db.execute(
        select(ChatMessage).where(ChatMessage.user_id == uid)
    )).scalars().all()
    out["chat_messages"] = [
        {
            "id": m.id,
            "room_id": m.room_id,
            "content": m.content,
            "deleted": bool(m.deleted),
            "created_at": iso(m.created_at),
        }
        for m in msgs
    ]

    requests = (await db.execute(
        select(MediaRequest).where(MediaRequest.user_id == uid)
    )).scalars().all()
    out["media_requests"] = [
        {
            "id": r.id,
            "tmdb_id": r.tmdb_id,
            "media_type": r.media_type,
            "title": r.title,
            "year": r.year,
            "status": r.status,
            "reject_reason": r.reject_reason,
            "auto_approved": bool(r.auto_approved),
            "requested_seasons": r.requested_seasons,
            "created_at": iso(r.created_at),
            "updated_at": iso(r.updated_at),
        }
        for r in requests
    ]

    out["poll_answers"] = await export_answers(db, uid)
    out["news_activity"] = await export_activity(db, uid)

    # What the admin decided about these titles is theirs, not the reporter's.
    reports = await db.execute(
        select(AdultMarkReport, AdultMark)
        .join(AdultMark, AdultMark.id == AdultMarkReport.mark_id)
        .where(AdultMarkReport.user_id == uid).order_by(AdultMarkReport.id)
    )
    out["adult_mark_reports"] = [
        {
            "id": report.id,
            "tmdb_id": mark.tmdb_id,
            "media_type": mark.media_type,
            "title": mark.title,
            "year": mark.year,
            "created_at": iso(report.created_at),
        }
        for report, mark in reports
    ]

    participations = (await db.execute(
        select(WatchPartyParticipant).where(WatchPartyParticipant.user_id == uid)
    )).scalars().all()
    out["watch_party_participants"] = [
        {
            "id": p.id,
            "party_id": p.party_id,
            "joined_at": iso(p.joined_at),
        }
        for p in participations
    ]

    history = (await db.execute(
        select(UserLoginHistory).where(UserLoginHistory.user_id == uid)
    )).scalars().all()
    out["user_login_history"] = [
        {
            "id": h.id,
            "source": h.source,
            "success": bool(h.success),
            "ip": h.ip,
            "user_agent": h.user_agent,
            "created_at": iso(h.created_at),
        }
        for h in history
    ]

    # The log holds the name typed, not an account id. Older than the account, a row is a
    # past holder's. A failure may carry a stranger's address.
    theirs = (SecurityAttempt.success == 1, SecurityAttempt.created_at >= user.created_at)
    names = await spellings_of(db, user.username, SecurityAttempt.username, *theirs)
    sign_ins = (await db.execute(
        select(SecurityAttempt)
        .where(SecurityAttempt.username.in_(names), *theirs)
        .order_by(SecurityAttempt.id)
    )).scalars().all()
    out["security_attempts"] = [
        {
            "id": a.id,
            "scope": a.scope,
            "ip": a.ip,
            "user_agent": a.user_agent,
            "created_at": iso(a.created_at),
        }
        for a in sign_ins
    ]

    out["account_sign_ins"] = [
        {"name": s.name, "device": s.device, "first_seen_at": iso(s.first_seen_at)}
        for s in await db.scalars(
            select(AccountSignIn)
            .where(AccountSignIn.user_id == uid, AccountSignIn.device.is_not(None))
            .order_by(AccountSignIn.id)
        )
    ]

    return out
