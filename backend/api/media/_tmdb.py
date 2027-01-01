"""TMDB proxy endpoints (search + details)."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import get_current_user
from constants.tmdb_media import TMDB_MEDIA_TYPES
from core.database import get_db
from core.i18n import get_request_locale
from core.rate_limit import PER_ITEM_LIMIT, admin_user_or_ip_key, limiter
from models.user import User
from services.tmdb import (
    get_media_detail,
    get_season_episodes,
    get_tv_seasons,
    release_before_tmdb,
    search_movie,
    search_tv,
)

router = APIRouter()


@router.get("/tmdb/search/movie")
@limiter.limit(PER_ITEM_LIMIT, key_func=admin_user_or_ip_key)
async def tmdb_search_movie(request: Request, q: str, language: str = None, year: int | None = None, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    await release_before_tmdb(db)
    return await search_movie(q, db, language=language, year=year)


@router.get("/tmdb/search/tv")
async def tmdb_search_tv(q: str, language: str = None, year: int | None = None, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    await release_before_tmdb(db)
    return await search_tv(q, db, language=language, year=year)


@router.get("/tmdb/tv/{tmdb_id}/seasons")
async def tmdb_seasons(tmdb_id: int, language: str = None, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    await release_before_tmdb(db)
    return await get_tv_seasons(tmdb_id, db, language=language)


@router.get("/tmdb/tv/{tmdb_id}/season/{season}")
async def tmdb_episodes(tmdb_id: int, season: int, language: str = None, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    await release_before_tmdb(db)
    return await get_season_episodes(tmdb_id, season, db, language=language)


@router.get("/tmdb/detail/{media_type}/{tmdb_id}")
async def tmdb_detail(media_type: str, tmdb_id: int, locale: str = Depends(get_request_locale), db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    """Return the full details of a movie or series (overview, backdrop, genres, runtime, ...)."""
    if media_type not in TMDB_MEDIA_TYPES:
        return {"error": "invalid_media_type"}
    await release_before_tmdb(db)
    return await get_media_detail(media_type, tmdb_id, db, locale=locale)
