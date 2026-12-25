"""Requests admin session: auto-provisioned profile + rq_token issuance."""
import logging
from datetime import datetime, timezone

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.auth import PORTAL_SCOPE
from core.database import insert_into
from models.portal.profile import UserProfile
from models.user import User
from services.portal import daily_digest as dd_svc
from services.portal.account_notifications import (
    announce_refused_tries,
    announce_sign_in,
)
from services.portal.admin import get_portal_flag, get_portal_int
from services.portal.admin_settings import HERO_TREND_COUNT_SETTING, PORTAL_SETTING_INTS
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.missing_setup import missing_setup
from services.portal.news import get_unread_news
from services.security import is_name_blocked, record_failure

from ._cookies import clear_session_cookie, set_session_cookie

logger = logging.getLogger("mediakeeper.api.auth")


async def _serialize_portal_ui_flags(
    db: AsyncSession,
    profile: UserProfile,
) -> dict:
    is_admin = profile.role == ROLE_ADMIN
    anonymize_requests = False if is_admin else await get_portal_flag(
        db,
        "portal.anonymize_requests",
    )
    return {
        "show_requests_tab": is_admin or not anonymize_requests,
        # Signing in lands on the home without a /auth/me round-trip, and the
        # home needs the banner size before any row answers to reserve its
        # place. Keep this block's shape in step with the one /auth/me serves.
        "hero_trend_count": await get_portal_int(db, HERO_TREND_COUNT_SETTING),
        "missing_setup": await missing_setup(db, is_admin=is_admin),
    }


async def _safe_serialize_portal_ui_flags(
    db: AsyncSession,
    profile: UserProfile,
) -> dict:
    try:
        return await _serialize_portal_ui_flags(db, profile)
    except Exception as exc:
        logger.warning(
            "[PORTAL_LOGIN] UI flags fallback for user_id=%s: %s",
            getattr(profile, "user_id", "unknown"),
            exc,
        )
        return {
            "show_requests_tab": True,
            "hero_trend_count": PORTAL_SETTING_INTS[HERO_TREND_COUNT_SETTING][0],
            "missing_setup": [],
        }


async def _safe_get_unread_news_count(db: AsyncSession, user_id: int) -> int:
    try:
        unread = await get_unread_news(db, user_id)
        return len(unread)
    except Exception as exc:
        logger.warning(
            "[PORTAL_LOGIN] unread news fallback for user_id=%s: %s",
            user_id,
            exc,
        )
        return 0


async def _stamp_login(
    db: AsyncSession,
    user_id: int,
    *,
    client_ip: str,
    user_agent: str | None,
) -> str | None:
    """Stamp the UserProfile with this sign-in, admin or member, so the admin
    "Users" page shows a real last sign-in (otherwise the profile only sees /me
    pings). Takes an id, not the account: a commit that fails in its flush
    expires every loaded object, which the failure log could not read back.
    Best effort: a failure is logged and rolled back, the sign-in goes on.
    Returns the browser the previous stamp held."""
    try:
        profile = (
            await db.execute(
                select(UserProfile).where(UserProfile.user_id == user_id)
            )
        ).scalar_one_or_none()
        if not profile:
            return None
        last_agent = profile.last_login_user_agent
        now = datetime.now(timezone.utc)
        profile.last_login_at = now
        profile.last_seen_at = now
        profile.last_login_ip = client_ip
        profile.last_login_user_agent = (user_agent or "")[:255] or None
        db.add(profile)
        await db.commit()
        return last_agent
    except Exception:
        logger.exception("[LOGIN] Profile stamp failed for user_id=%s", user_id)
        await db.rollback()
        return None


async def _finish_sign_in(
    db: AsyncSession, user_id: int, attempt_id: int, client_ip: str, user_agent: str | None,
) -> None:
    """The last of a sign-in: its stamp, and its owner told if the device is new."""
    last_agent = await _stamp_login(db, user_id, client_ip=client_ip, user_agent=user_agent)
    announce_sign_in(user_id, attempt_id, last_agent)


async def _count_refused_try(
    db: AsyncSession, client_ip: str, name: str, scope: str, user_agent: str | None,
    *, on_address: bool = True,
) -> None:
    """Log a refused sign-in; the one that gets the name blocked is news to its owner.

    Handed over whether or not the name is anybody's, so that the answer never
    tells one from the other.
    """
    if await record_failure(db, client_ip, name, scope, user_agent, on_address=on_address):
        announce_refused_tries(name)


async def ensure_portal_admin_profile(
    current: User,
    db: AsyncSession,
) -> UserProfile:
    """Create/upgrade the Requests profile for a backoffice admin."""
    theirs = select(UserProfile).where(UserProfile.user_id == current.id)
    profile = (await db.execute(theirs)).scalar_one_or_none()

    if not profile:
        # The first page they open asks for several things at once: each call comes here.
        await db.execute(
            insert_into(db, UserProfile).values(
                user_id=current.id,
                display_name=current.username,
                role=ROLE_ADMIN,
                account_active=True,
                source="local",
            ).on_conflict_do_nothing(index_elements=["user_id"])
        )
        await db.commit()
        profile = (await db.execute(theirs)).scalar_one()

    touched = promoted = profile.role != ROLE_ADMIN
    if promoted:
        profile.role = ROLE_ADMIN
    if not profile.account_active:
        profile.account_active = True
        touched = True
    if not profile.source and not profile.emby_user_id:
        profile.source = "local"
        touched = True

    if touched:
        db.add(profile)
        await db.commit()
        await db.refresh(profile)
    if promoted:
        dd_svc.clear_cache()  # the digest shows the administrator icon beside the name

    return profile


async def grant_portal_admin_session(
    request: Request,
    response: Response,
    current: User,
    db: AsyncSession,
    session: dict,
) -> bool:
    """Provision the admin Requests profile and issue the rq_token cookie: the portal side of
    this session of the backoffice, closed with it. Not while their name is blocked there:
    False, and the backoffice stays open to them."""
    # Before the block is looked for: one set right after closes nothing on a profile never let in.
    await ensure_portal_admin_profile(current, db)
    blocked = await is_name_blocked(db, current.id, PORTAL_SCOPE)
    await db.commit()  # gives the account back
    if blocked:
        logger.warning("[PORTAL_LOGIN] Portal refused, name blocked: user_id=%s", current.id)
        clear_session_cookie(response, PORTAL_SCOPE)
        return False
    set_session_cookie(request, response, session, PORTAL_SCOPE)
    return True
