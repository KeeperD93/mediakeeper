"""A folder as the new media manager opens it."""
import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from api.auth import admin_at_the_files
from models.user import User
from services.file_manager import view_folder

router = APIRouter()


@router.get("/folder/{folder_key}")
async def open_folder(
    folder_key: str,
    path: Annotated[str, Query(max_length=4096)] = "",
    opened: Annotated[list[str] | None, Query(alias="open", max_length=1000)] = None,
    _: User = Depends(admin_at_the_files),
) -> dict:
    """What a folder holds and the folders beside it, or the files of several of its folders together."""
    return await asyncio.to_thread(view_folder, folder_key, path, opened or ())
