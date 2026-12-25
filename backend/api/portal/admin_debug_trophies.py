"""Admin debug: the catalogue of the trophies, who holds each, and how far one member is.

Mounted under ``/api/portal/admin/debug``, admin role only. Nothing here writes.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal.deps import require_admin
from core.database import get_db
from services.portal import trophy_catalogue

router = APIRouter(
    prefix="/admin/debug", tags=["portal-admin-debug"], dependencies=[Depends(require_admin)],
)


@router.get("/achievements")
async def debug_list_achievements(db: AsyncSession = Depends(get_db)):
    return await trophy_catalogue.list_trophies(db)


@router.get("/achievements/{achievement_id}/holders")
async def debug_trophy_holders(achievement_id: str, db: AsyncSession = Depends(get_db)):
    holders = await trophy_catalogue.list_holders(db, achievement_id)
    if holders is None:
        raise HTTPException(status_code=404, detail="achievement_not_found")
    return {"items": holders}


@router.get("/users/{user_id}/achievements")
async def debug_member_progress(user_id: int, db: AsyncSession = Depends(get_db)):
    progress = await trophy_catalogue.member_progress(db, user_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="user_not_found")
    return progress
