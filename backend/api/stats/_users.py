"""Liste + profils user, hide/unhide, delete, merge."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from api._recalculation import OUTSIDE_RECALCULATION
from api.auth import get_current_user
from core.database import get_db
from models.user import User
from services.stats import (
    delete_user_stats,
    get_user_profile,
    get_users_stats,
    hide_user,
    merge_user_stats,
    unhide_user,
)
from services.stats_aggregator.users_admin import is_on_emby, is_somebody

logger = logging.getLogger("mediakeeper.api.stats")
router = APIRouter()


class MergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_user_id: str


@router.get("/users")
async def users(
    page: int = Query(1, ge=1),
    per_page: int = Query(30, ge=1, le=500),
    sort_by: str = Query("last_seen"),
    sort_order: str = Query("desc"),
    search: str = Query(""),
    show_hidden: bool = Query(False),
    historical_only: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Liste des users with stats de playback."""
    return await get_users_stats(db, page=page, per_page=per_page,
                                  sort_by=sort_by, sort_order=sort_order,
                                  search=search, show_hidden=show_hidden,
                                  historical_only=historical_only)


@router.get("/users/{user_id}/profile")
async def user_profile(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Detailed user profile."""
    return await get_user_profile(db, user_id=user_id)


@router.get("/user_profile")
async def user_profile_query(
    user_id: str = Query(...),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Detailed user profile (via query param for special characters)."""
    logger.debug("API Request: fetching profile for user_id='%s'", user_id)
    try:
        return await get_user_profile(db, user_id=user_id)
    except DBAPIError:  # has a handler of its own
        raise
    except Exception as e:
        logger.exception("Error fetching profile for user_id='%s': %s", user_id, e)
        raise HTTPException(status_code=500, detail="user_profile_failed")


@router.post("/users/{user_id}/hide")
async def hide_user_endpoint(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Masque un user des statistiques."""
    hidden = await hide_user(db, user_id)
    logger.info("User %s hidden by %s", user_id, _.id)
    return {"hidden_users": hidden}


@router.post("/users/{user_id}/unhide")
async def unhide_user_endpoint(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Unhide a hidden user."""
    hidden = await unhide_user(db, user_id)
    logger.info("User %s unhidden by %s", user_id, _.id)
    return {"hidden_users": hidden}


@router.delete("/users/{user_id}", dependencies=OUTSIDE_RECALCULATION)
async def delete_user_endpoint(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Delete all playback data for one user."""
    deleted = await delete_user_stats(db, user_id, admin_user_id=_.id)
    logger.info("%s session(s) deleted for user %s by %s", deleted, user_id, _.id)
    return {"deleted": deleted}


@router.post("/users/{user_id}/merge", dependencies=OUTSIDE_RECALCULATION)
async def merge_user_endpoint(
    user_id: str,
    req: MergeRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Merge one user's data into another."""
    if user_id == req.target_user_id:
        raise HTTPException(status_code=400, detail="cannot_merge_self")
    # A page left open can name somebody erased since: their plays would go to nobody, with no way back.
    if not await is_somebody(db, req.target_user_id) and not await is_on_emby(db, req.target_user_id):
        raise HTTPException(status_code=404, detail="user_not_found")
    merged = await merge_user_stats(
        db, source_user_id=user_id, target_user_id=req.target_user_id, admin_user_id=_.id,
    )
    logger.info("%s session(s) merged from %s to %s by %s", merged, user_id, req.target_user_id, _.id)
    return {"merged": merged}


@router.get("/portal-monthly-leaderboard")
async def portal_monthly_leaderboard(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Top portal users by XP for the current month.

    Served under ``/api/stats`` with MediaKeeper admin auth so the
    backoffice dashboard widget can render without requiring the admin
    to also hold a Portal session cookie (which was causing a 401 on
    first load). The payload is intentionally aggregate-only — no
    per-viewer ranking, no personal stats.
    """
    from services.portal.profile_stats_ranking import (
        LEADERBOARD_VISIBLE,
        compute_leaderboard_only,
    )
    try:
        result = await compute_leaderboard_only(db, limit=LEADERBOARD_VISIBLE)
        return {"leaderboard": result["items"]}
    except Exception as e:
        logger.debug("[PORTAL-LEADERBOARD] error: %s", e)
        return {"leaderboard": []}
