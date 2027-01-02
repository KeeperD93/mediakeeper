"""How media files are named: the models, and what is asked of every name."""
import asyncio
import os
from collections.abc import Iterable
from pathlib import Path, PurePath
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import get_current_user
from core.database import get_db
from core.i18n import get_request_locale
from core.rate_limit import PER_ITEM_LIMIT, admin_user_or_ip_key, limiter
from models.user import User
from services.file_manager import NamedFolder, PutAway, name_folders
from services.instance_time import today_iso
from services.media_manager._paths import _ensure_within_media_roots, _media_roots
from services.media_manager.release_tags import get_tags
from services.media_names import (
    Asked,
    Catalogue,
    KnownFile,
    NamingSettings,
    Place,
    Proposal,
    get_naming,
    name_known,
    propose,
    save_naming,
    why_refused,
)
from services.tmdb import tmdb_language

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


def _places_of(paths: Iterable[str]) -> list[Place]:
    """Where these files are in the folders of the media, as the list of files gives their paths."""
    # The deepest first: one may be inside another.
    roots = sorted(_media_roots(), key=lambda root: len(root.parts), reverse=True)
    places = []
    for path in map(PurePath, paths):
        root = next((root for root in roots if root in path.parents), None)
        if root is None:
            raise HTTPException(status_code=400, detail="path_not_allowed")
        places.append(Place(str(root), path.relative_to(root).parts[:-1], path.name))
    return places


def _names_in(folders: Iterable[tuple[str, ...]]) -> dict[tuple[str, ...], list[str]]:
    """The names already in each folder, none for one that cannot be read: renaming looks again."""
    found = {}
    for folder in folders:
        target = _ensure_within_media_roots(str(Path(*folder)))
        try:
            found[folder] = os.listdir(target) if target else []
        except OSError:
            found[folder] = []
    return found


@router.post("/naming/propose")
@limiter.limit(PER_ITEM_LIMIT, key_func=admin_user_or_ip_key)
async def propose_names(
    request: Request, req: Asked, locale: str = Depends(get_request_locale),
    db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user),
) -> Proposal:
    """The name each of these files should bear. Nothing is renamed here."""
    places = await asyncio.to_thread(_places_of, [file.path for file in req.files])
    language = tmdb_language(req.naming.language or locale)
    ignored, catalogue = await get_tags(db), Catalogue(db, language)
    today = await today_iso(db)
    # From here on, the database is not needed: a disk and TMDB may both be long to answer.
    await catalogue.open()
    neighbours = await asyncio.to_thread(_names_in, {place.folder for place in places})
    return await propose(req, places, neighbours, catalogue, ignored, language, today, PutAway(ignored))


class FoldersRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paths: list[Annotated[str, Field(min_length=1, max_length=4096)]] = Field(min_length=1, max_length=500)
    # That of the titles, when the page has one of its own.
    language: str = Field("", max_length=10)


@router.post("/naming/folders")
@limiter.limit(PER_ITEM_LIMIT, key_func=admin_user_or_ip_key)
async def propose_folder_names(
    request: Request, req: FoldersRequest, locale: str = Depends(get_request_locale),
    db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user),
) -> list[NamedFolder]:
    """The name each of these folders should bear. Nothing is renamed here."""
    language = tmdb_language(req.language or locale)
    ignored, catalogue = await get_tags(db), Catalogue(db, language)
    await catalogue.open()
    return await name_folders(req.paths, catalogue, ignored, language)


class KnownFilesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: list[KnownFile] = Field(min_length=1, max_length=5000)


class WrittenNames(BaseModel):
    # In the order of the files, ``None`` where the settings leave nothing of a name.
    names: list[str | None]


@router.post("/naming/write")
@limiter.limit(PER_ITEM_LIMIT, key_func=admin_user_or_ip_key)
async def write_names(
    request: Request, req: KnownFilesRequest, locale: str = Depends(get_request_locale),
    db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user),
) -> WrittenNames:
    """The names of files whose title and number are known, by the settings saved for everyone."""
    settings = await get_naming(db)
    language = tmdb_language(settings.language or locale)
    return WrittenNames(names=[name_known(file, settings, language) for file in req.files])
