"""Pause days of the day streaks, under ``/api/portal/admin/streak-pauses``: admin role only.

A pause added or removed is traced: trophies gained through it are not taken back.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from api._portal_admin_users_helpers import client_ip, client_ua
from api.portal.deps import require_admin
from constants.streak_pauses import PAUSE_NOT_FOUND
from core.database import get_db
from models.portal.profile import UserProfile
from models.user import User
from services.portal import daily_digest as dd_svc
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import (
    ACTION_SYSTEM_STREAK_PAUSE_ADDED,
    ACTION_SYSTEM_STREAK_PAUSE_REMOVED,
)
from services.portal.streak_pauses import (
    PauseRefused,
    add_pause,
    list_pauses,
    remove_pause,
)

router = APIRouter(prefix="/admin/streak-pauses", tags=["portal-admin"])


class StreakPauseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: date
    end: date


async def _save(
    db: AsyncSession, request: Request, admin_user_id: int, action: str, payload: dict,
) -> dict:
    """Commit the change with its trace. Returns the periods left."""
    await record_audit(
        db,
        admin_user_id=admin_user_id,
        target_user_id=None,
        action=action,
        payload=payload,
        ip=client_ip(request),
        user_agent=client_ua(request),
        commit=False,
    )
    await db.commit()
    dd_svc.clear_cache()  # the digest shows the day streak
    return {"pauses": await list_pauses(db)}


@router.get("")
async def get_streak_pauses(
    _: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Every period, declared or detected, the latest first."""
    return {"pauses": await list_pauses(db)}


@router.post("")
async def post_streak_pause(
    body: StreakPauseCreate,
    request: Request,
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Declare a period; those it overlaps merge into it."""
    # Read before a rollback, which expires these rows.
    admin_user_id = admin[0].id
    try:
        added, absorbed = await add_pause(db, body.start, body.end)
    except PauseRefused as exc:
        await db.rollback()
        raise HTTPException(status_code=422, detail=exc.code) from exc
    return await _save(
        db, request, admin_user_id, ACTION_SYSTEM_STREAK_PAUSE_ADDED, {"added": added, "merged": absorbed},
    )


@router.delete("/{start}")
async def delete_streak_pause(
    start: date,
    request: Request,
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Remove the period that starts on ``start``."""
    admin_user_id = admin[0].id
    removed = await remove_pause(db, start)
    if removed is None:
        await db.rollback()
        raise HTTPException(status_code=404, detail=PAUSE_NOT_FOUND)
    return await _save(db, request, admin_user_id, ACTION_SYSTEM_STREAK_PAUSE_REMOVED, {"removed": removed})
