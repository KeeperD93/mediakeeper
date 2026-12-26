"""Portal session: the signed-in member (/me).

Signing in goes through /api/auth/portal-login, signing out through /api/auth/logout.
"""
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import get_db, release_connection
from core.rate_limit import limiter, portal_user_or_ip_key
from api.auth._csrf import ensure_csrf_cookie
from api.portal.deps import get_profile_even_closed
from models.user import User
from models.portal.profile import UserProfile
from services.portal.profiles import serialize_profile_with_effective_lang
from services.portal.news import get_unread_news
from services.feedback import get_feedback_config
from services.portal.achievements import safe_check_all_achievements_in_new_session
from services.portal.admin import get_donation_config, get_portal_flag, get_portal_int
from services.portal.admin_settings import HERO_TREND_COUNT_SETTING, PORTAL_SETTING_INTS
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.missing_setup import missing_setup
from services.portal.trophy_rules import POLLS_ANSWERED
from services.portal.xp import grant_daily_login_xp

logger = logging.getLogger("mediakeeper.portal.auth")
router = APIRouter(prefix="/auth", tags=["portal-auth"])


async def _serialize_ui_flags(db: AsyncSession, profile: UserProfile) -> dict:
    is_admin = profile.role == ROLE_ADMIN
    anonymize_requests = False if is_admin else await get_portal_flag(
        db,
        "portal.anonymize_requests",
    )
    allow_adult_requests = is_admin or await get_portal_flag(
        db,
        "portal.allow_adult_requests",
    )
    feedback = await get_feedback_config(db)
    return {
        "show_requests_tab": is_admin or not anonymize_requests,
        "allow_adult_requests": allow_adult_requests,
        "donation": await get_donation_config(db),
        "feedback_enabled": bool(feedback["enabled"] and feedback["webhook_url"]),
        "can_report": is_admin or bool(profile.can_report_feedback),
        # How many titles the home banner holds, 0 when the admin turned it
        # off. /portal/featured carries it too, but the home needs it before
        # any row has answered to reserve the banner's place and stop the
        # page jumping down when it lands.
        "hero_trend_count": await get_portal_int(db, HERO_TREND_COUNT_SETTING),
        "missing_setup": await missing_setup(db, is_admin=is_admin),
    }


async def _safe_serialize_ui_flags(db: AsyncSession, profile: UserProfile) -> dict:
    try:
        return await _serialize_ui_flags(db, profile)
    except Exception as exc:
        logger.warning(
            "[PORTAL_AUTH] UI flags fallback for user_id=%s: %s",
            profile.user_id, exc,
        )
        # Mirror the full success shape so the frontend never reads an absent
        # flag on the degraded path (fail-closed: the request button stays
        # disabled rather than wrongly enabled).
        return {
            "show_requests_tab": True,
            "allow_adult_requests": False,
            "donation": {"enabled": False, "url": "", "message": "", "button_label": ""},
            "feedback_enabled": False,
            "can_report": False,
            # The banner is on by default: reserving its place is the right
            # guess when the setting cannot be read.
            "hero_trend_count": PORTAL_SETTING_INTS[HERO_TREND_COUNT_SETTING][0],
            "missing_setup": [],
        }


async def _safe_get_unread_news(db: AsyncSession, user_id: int) -> list[dict]:
    try:
        return await get_unread_news(db, user_id)
    except Exception as exc:
        logger.warning(
            "[PORTAL_AUTH] unread news fallback for user_id=%s: %s", user_id, exc,
        )
        return []


async def _save_visit(db: AsyncSession, user: User, profile: UserProfile) -> bool:
    """What this visit leaves behind: when it was, and the XP of the day if it is the first, which
    is returned. A failure costs it alone: the portal opens all the same, and the next visit makes
    up for it."""
    user_id = user.id
    try:
        # Bump last_seen_at so the admin "Users" page can drive its online
        # indicator. We only re-write when the previous bump is older than
        # 30s to avoid hammering the DB on a noisy /me poll.
        now = datetime.now(timezone.utc)
        previous = profile.last_seen_at
        if previous is None or previous.tzinfo is None or (now - previous) > timedelta(seconds=30):
            profile.last_seen_at = now
            await db.commit()
        return await grant_daily_login_xp(db, user_id) is not None
    except Exception as exc:
        logger.warning("[PORTAL_ME] visit not saved for user_id=%s: %s", user_id, exc)
        await db.rollback()
        # Rolled back, neither can be read any more until it is loaded again.
        await db.refresh(user)
        await db.refresh(profile)
        return False


@router.get("/me")
# Per member: refused because of a neighbour behind the same address, a signed-in
# member would be sent to the sign-in page.
@limiter.limit("120/minute", key_func=portal_user_or_ip_key)
async def portal_me(
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    up: tuple[User, UserProfile] = Depends(get_profile_even_closed),
    db: AsyncSession = Depends(get_db),
):
    """Get current portal user info."""
    ensure_csrf_cookie(response, request)
    user, profile = up
    if await _save_visit(db, user, profile):
        # A poll that hides the names pays once it is over, and says nothing then: its trophy would
        # wait for a film or a message that never comes from whoever only votes.
        background_tasks.add_task(
            safe_check_all_achievements_in_new_session, user.id, "first_visit", only=(POLLS_ANSWERED,),
        )

    unread = await _safe_get_unread_news(db, user.id)
    told = {
        "profile": await serialize_profile_with_effective_lang(db, profile, user=user),
        "unread_news_count": len(unread),
        "ui": await _safe_serialize_ui_flags(db, profile),
        "gdpr": await _safe_serialize_gdpr(db, user),
    }
    # What follows the answer takes one of its own: fifteen first visits at once would each wait for another's.
    await release_connection(db)
    return told


async def _safe_serialize_gdpr(db: AsyncSession, user: User) -> dict:
    """Expose the toggle + this user's pending deletion timestamp.

    The UI uses ``enabled`` to decide whether to show the Privacy tab,
    and ``pending_deletion_at`` to render the grace-period banner. A DB
    hiccup must not break ``/me`` — fall back to the disabling defaults.
    """
    try:
        from services.portal.gdpr import is_gdpr_enabled
        enabled = await is_gdpr_enabled(db)
    except Exception as exc:
        logger.warning(
            "[PORTAL_AUTH] GDPR flags fallback for user_id=%s: %s", user.id, exc,
        )
        enabled = False
    pending = user.pending_deletion_at
    requested = user.deletion_requested_at
    return {
        "enabled": bool(enabled),
        "deletion_requested_at": requested.isoformat() if requested else None,
        "pending_deletion_at": pending.isoformat() if pending else None,
    }
