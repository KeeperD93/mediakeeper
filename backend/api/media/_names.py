"""How media files are named: the models, and what is asked of every name."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import get_current_user
from core.database import get_db
from models.user import User
from services.media_names import NamingSettings, get_naming, save_naming, why_refused

router = APIRouter()


class NamingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settings: NamingSettings
    # Those the page showed before the change.
    replaces: NamingSettings


@router.get("/naming")
async def read_naming(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)) -> NamingSettings:
    return await get_naming(db)


@router.put("/naming")
async def write_naming(
    req: NamingRequest, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user),
) -> NamingSettings:
    """Save how files are named, unless another administrator did since the page was read."""
    refusal = why_refused(req.settings)
    if refusal:
        raise HTTPException(status_code=400, detail=refusal)
    if not await save_naming(db, req.settings, req.replaces):
        raise HTTPException(status_code=409, detail="naming_changed")
    return req.settings
