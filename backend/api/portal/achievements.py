"""Portal achievement and leaderboard endpoints."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal.deps import get_current_profile, get_request_lang
from constants.leaderboard import LeaderboardPeriod
from core.database import get_db
from core.rate_limit import limiter, portal_user_or_ip_key
from models.portal.profile import UserProfile
from models.user import User
from services.portal import achievements as ach_svc
from services.portal import unlock_window
from services.portal.achievement_defs import ACHIEVEMENT_DEFS
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.profile_stats_ranking import (
    LEADERBOARD_FULL_DEFAULT,
    compute_leaderboard_only,
)
from services.portal.trophy_details import get_trophy_details

router = APIRouter(prefix="/achievements", tags=["portal-achievements"])


@router.get("")
async def list_achievements(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Get all achievements with current user's progress + rarity."""
    user, _ = up
    return await ach_svc.get_achievements_for_profile(db, user.id)


@router.get("/me")
async def my_achievements(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Get current user's achievement progress (profile page format)."""
    user, _ = up
    return await ach_svc.get_achievements_for_profile(db, user.id)


@router.get("/unlocks")
async def unlocks_to_show(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """The trophies the "Trophy unlocked!" window still has to show the caller."""
    user, _ = up
    return {"items": await unlock_window.list_due(db, user.id)}


# Spelled as the catalogue does: the database refuses some characters, a null one first.
_ID_PATTERN = r"^\w{1,50}$"


@router.get("/{achievement_id}/details")
@limiter.shared_limit("30/minute", scope="trophy-details", key_func=portal_user_or_ip_key)
async def trophy_details(
    request: Request,
    achievement_id: Annotated[str, Path(pattern=_ID_PATTERN)],
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """The languages, genres, decades or libraries a trophy has counted for the caller, and nobody else."""
    user, _ = up
    details = await get_trophy_details(db, user.id, achievement_id)
    if details is None:
        raise HTTPException(status_code=404, detail="not_found")
    return details


class ShownUnlocks(BaseModel):
    """The trophies a page is about to show. No more than there are."""

    model_config = ConfigDict(extra="forbid")
    achievement_ids: list[Annotated[str, Field(pattern=_ID_PATTERN)]] = Field(
        ..., min_length=1, max_length=len(ACHIEVEMENT_DEFS),
    )


@router.post("/unlocks/shown")
@limiter.limit("60/minute", key_func=portal_user_or_ip_key)
async def unlocks_shown(
    request: Request,
    body: ShownUnlocks,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Asked before showing: the page shows the trophies answered, and those alone. The others
    were shown on another page, or are not the caller's."""
    user, _ = up
    return {"shown": await unlock_window.mark_shown(db, user.id, body.achievement_ids)}


@router.get("/user/{user_id}")
async def user_achievements(
    user_id: int,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Get another user's achievements (only unlocked shown).

    404 when the target profile is missing, deactivated, private or
    admin (unless the caller is looking at themselves). Without this
    gate an attacker could enumerate the admin account's trophies even
    when ``role=admin`` profiles are hidden everywhere else.
    """
    me, _ = up
    target = (await db.execute(
        select(UserProfile).where(UserProfile.user_id == user_id)
    )).scalar_one_or_none()
    if not target or not target.account_active:
        raise HTTPException(status_code=404, detail="profile_not_found")
    is_self = me.id == user_id
    if target.role == ROLE_ADMIN and not is_self:
        raise HTTPException(status_code=404, detail="profile_not_found")
    if not is_self and not target.is_public:
        # Fail-closed: 404 for any account the caller cannot read,
        # regardless of the underlying reason.
        raise HTTPException(status_code=404, detail="profile_not_found")

    return await ach_svc.get_achievements_of_another(db, user_id, reader_id=me.id)


class PinRequest(BaseModel):
    achievement_id: str


@router.post("/pin")
async def pin_badge(
    body: PinRequest,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Pin an unlocked achievement to profile (max 5)."""
    user, _ = up
    ok = await ach_svc.pin_badge(db, user.id, body.achievement_id)
    if not ok:
        raise HTTPException(400, "Cannot pin: not unlocked or max 5 reached")
    return {"ok": True}


@router.post("/unpin")
async def unpin_badge(
    body: PinRequest,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Unpin a badge from profile."""
    user, _ = up
    await ach_svc.unpin_badge(db, user.id, body.achievement_id)
    return {"ok": True}


@router.post("/check")
@limiter.limit("6/minute", key_func=portal_user_or_ip_key)
async def check_achievements(
    request: Request,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Force-check all achievements for current user. Returns newly unlocked."""
    user, profile = up
    unlocks = await ach_svc.safe_check_all_achievements(
        db, user.id, source="manual_check", silent=False,
    )
    return {"unlocked": unlocks}


@router.get("/leaderboard")
async def leaderboard(
    limit: int = Query(20, ge=1, le=100),
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_request_lang),
):
    """Top users by XP with achievement count."""
    return {"items": await ach_svc.get_leaderboard(db, limit, lang=lang)}


@router.get("/leaderboard/activity")
@limiter.limit("60/minute", key_func=portal_user_or_ip_key)
async def activity_leaderboard(
    request: Request,
    period: LeaderboardPeriod = Query(LeaderboardPeriod.MONTH),
    limit: int = Query(LEADERBOARD_FULL_DEFAULT, ge=1, le=LEADERBOARD_FULL_DEFAULT),
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_request_lang),
):
    """Top players by activity XP over ``period`` — feeds the /portal/leaderboard page.

    Shares its trust boundary with the profile mini-leaderboard: any
    authenticated portal user can view the full ranking, the excluded
    users (local accounts, soft-deleted, deactivated, private) are filtered out by
    :func:`compute_leaderboard_only` itself. The payload bundles
    ``items`` (gc-lb-* rows), ``viewer_rank`` / ``viewer_entry`` when
    the caller is out of top-N, and ``stats`` for the live bar.
    """
    user, _ = up
    return await compute_leaderboard_only(
        db, period=period, limit=limit, viewer_user_id=user.id, lang=lang,
    )
