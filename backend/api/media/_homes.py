"""Where the titles of a selection are put away in the media."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import get_current_user
from core.database import get_db, release_connection
from core.i18n import get_request_locale
from models.user import User
from services.emby.library import get_library_folders
from services.file_manager import (
    Arriving,
    Home,
    There,
    Title,
    find_already,
    find_homes,
)
from services.media_manager import MEDIA_FOLDERS
from services.media_manager.release_tags import get_tags
from services.tmdb import tmdb_language

router = APIRouter()

_LAST_SEASON = 9999


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TitleToPutAway(_Strict):
    title: str = Field(min_length=1, max_length=300)
    # The one it has in its own country: a folder may bear it.
    original: str = Field("", max_length=300)
    year: int | None = Field(None, ge=1800, le=2200)
    is_series: bool
    season: int | None = Field(None, ge=0, le=_LAST_SEASON)
    # The languages its files announce: some mark the folder of a season with them.
    audio: str = Field("", max_length=100)


class AskedHomes(_Strict):
    titles: list[TitleToPutAway] = Field(min_length=1, max_length=5000)
    # Keys of places of the media: where the files are, and where a title that has no folder yet goes, if it was said.
    here: str
    new_series: str | None = None
    new_films: str | None = None
    # That of the titles, as the page names files: a season folder is made in it where no other shows the way.
    language: str = Field("", max_length=10)


class ArrivingFile(_Strict):
    path: str = Field(min_length=1, max_length=4096)
    folder: str = Field(min_length=1, max_length=4096)
    name: str = Field(min_length=1, max_length=255)
    title: TitleToPutAway
    first: int | None = Field(None, ge=0)
    last: int | None = Field(None, ge=0)


class AskedAlready(_Strict):
    files: list[ArrivingFile] = Field(min_length=1, max_length=5000)


@router.post("/already")
async def already(
    req: AskedAlready, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user),
) -> list[list[There]]:
    """For each of these files, in the same order, those its place has of the same episode or film, under other names."""
    ignored = await get_tags(db)
    await release_connection(db)
    arriving = [
        Arriving(one.path, one.folder, one.name, Title(**one.title.model_dump()), one.first, one.last) for one in req.files
    ]
    return await asyncio.to_thread(find_already, arriving, ignored)


@router.post("/homes")
async def homes(
    req: AskedHomes, locale: str = Depends(get_request_locale),
    db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user),
) -> list[Home | None]:
    """The folder of each of these titles, in the same order. None is made here."""
    if not {req.here, req.new_series or req.here, req.new_films or req.here} <= MEDIA_FOLDERS.keys():
        raise HTTPException(status_code=404, detail="category_not_found")
    ignored = await get_tags(db)
    libraries = await get_library_folders(db)
    await release_connection(db)
    return await asyncio.to_thread(
        find_homes, dict(MEDIA_FOLDERS), [Title(**one.model_dump()) for one in req.titles], ignored,
        tmdb_language(req.language or locale), here=req.here, new_series=req.new_series, new_films=req.new_films, libraries=libraries,
    )
