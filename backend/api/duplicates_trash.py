"""The trash of the Duplicates page: what waits there, its return, its end, and how long it is kept."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import admin_at_the_files, get_current_user
from constants.duplicate_errors import TRASH_SETTINGS_CHANGED
from constants.duplicate_trash import TRASH_DAYS_MAX
from core.database import get_db
from core.rate_limit import PER_ITEM_LIMIT, admin_user_or_ip_key, limiter
from models.user import User
from services.duplicate_trash import (
    TrashSettings,
    delete_from_trash,
    forget_in_trash,
    get_trash_settings,
    list_trash,
    restore_from_trash,
    save_trash_settings,
    why_it_does_not_empty,
)
from services.duplicates import forget_list

router = APIRouter(prefix="/api/duplicates/trash", tags=["duplicates"])


@router.get("")
async def read_trash(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    """``task``: what keeps the trash from emptying, one day after the other."""
    task = await why_it_does_not_empty(db)
    return {**await list_trash(db), "task": task}


@router.get("/settings")
async def read_settings(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    """Apart from what the trash holds, which waits for the disks."""
    return (await get_trash_settings(db))._asdict()


class EntriesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Never a path: the page only names what was listed.
    ids: list[Annotated[str, Field(pattern="^[0-9a-f]{32}$")]] = Field(min_length=1, max_length=100)


@router.post("/restore")
@limiter.limit(PER_ITEM_LIMIT, key_func=admin_user_or_ip_key)
async def restore_entries(
    req: EntriesRequest, request: Request, db: AsyncSession = Depends(get_db), _: User = Depends(admin_at_the_files),
):
    results = await restore_from_trash(db, req.ids)
    forget_list()
    return {"results": results}


@router.post("/delete")
@limiter.limit(PER_ITEM_LIMIT, key_func=admin_user_or_ip_key)
async def delete_entries(
    req: EntriesRequest, request: Request, db: AsyncSession = Depends(get_db), _: User = Depends(admin_at_the_files),
):
    return {"results": await delete_from_trash(db, req.ids)}


@router.post("/forget")
@limiter.limit(PER_ITEM_LIMIT, key_func=admin_user_or_ip_key)
async def forget_entries(
    req: EntriesRequest, request: Request, db: AsyncSession = Depends(get_db), _: User = Depends(admin_at_the_files),
):
    """Take off the list files that are no longer there. One that is after all stays: nothing is deleted."""
    return {"results": await forget_in_trash(db, req.ids)}


class ShownSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    on: bool
    days: int = Field(ge=1, le=TRASH_DAYS_MAX)


class TrashSettingsRequest(ShownSettings):
    # What the page showed before the change.
    replaces: ShownSettings


@router.put("/settings")
async def write_settings(
    req: TrashSettingsRequest, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user),
):
    new, shown = TrashSettings(req.on, req.days), TrashSettings(**req.replaces.model_dump())
    if not await save_trash_settings(db, new, shown):
        raise HTTPException(status_code=409, detail=TRASH_SETTINGS_CHANGED)
    return new._asdict()
