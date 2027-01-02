"""Endpoints: retention (config + immediate application)."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import get_current_user
from core.database import get_db
from models.user import User
from services.backup import (
    KEEP_LAST_COMPLETE_KEY,
    RETENTION_DAYS_KEY,
    apply_configured_retention,
)
from services.settings import set_settings_map

from ._schemas import RetentionRequest

router = APIRouter()


@router.post("/retention")
async def set_retention(
    req: RetentionRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    policy = {RETENTION_DAYS_KEY: str(req.days)}
    if req.keep_last_complete is not None:
        policy[KEEP_LAST_COMPLETE_KEY] = "true" if req.keep_last_complete else "false"
    await set_settings_map(db, policy)
    return {"success": True, "days": req.days}


@router.post("/apply-retention")
async def apply_retention_now(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    removed = await apply_configured_retention(db)
    return {"success": True, "removed": removed}
