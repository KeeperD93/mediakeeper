"""The series a member follows and the films they wait for: each member reads and changes
their own, and nobody else's."""
from collections.abc import Awaitable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal.deps import get_current_profile
from constants.adult_marks import MAX_DB_INT
from constants.follows import (
    ERR_ADULT_HIDDEN,
    ERR_ALREADY_IN_LIBRARY,
    ERR_ALREADY_RELEASED,
    ERR_TITLE_UNAVAILABLE,
    ERR_TOO_MANY_FOLLOWED,
)
from core.database import get_db
from core.i18n import get_request_locale
from core.rate_limit import limiter, portal_user_or_ip_key
from models.portal.profile import UserProfile
from models.user import User
from services.portal import follows

router = APIRouter(prefix="/follows", tags=["portal-follows"])

_HTTP_STATUS_OF_ERROR = {
    ERR_ADULT_HIDDEN: 403,
    ERR_ALREADY_IN_LIBRARY: 409,
    ERR_ALREADY_RELEASED: 409,
    ERR_TOO_MANY_FOLLOWED: 409,
    ERR_TITLE_UNAVAILABLE: 503,
}

Member = Annotated[tuple[User, UserProfile], Depends(get_current_profile)]
Db = Annotated[AsyncSession, Depends(get_db)]
Locale = Annotated[str, Depends(get_request_locale)]
TmdbId = Annotated[int, Path(ge=1, le=MAX_DB_INT)]


async def _keep(kept: Awaitable[None]) -> dict:
    try:
        await kept
    except follows.FollowRefused as exc:
        raise HTTPException(status_code=_HTTP_STATUS_OF_ERROR[exc.code], detail=exc.code) from exc
    return {"success": True}


@router.get("/series")
async def followed_series(up: Member, db: Db, locale: Locale):
    user, profile = up
    return {"items": await follows.list_followed_series(
        db, user.id, locale=locale, hide_adult=bool(profile.hide_adult),
    )}


@router.post("/series/{tmdb_id}")
@limiter.shared_limit("30/minute", scope="follow-title", key_func=portal_user_or_ip_key)
async def follow_series(tmdb_id: TmdbId, request: Request, up: Member, db: Db, locale: Locale):
    user, profile = up
    return await _keep(follows.follow_series(
        db, user.id, tmdb_id, locale=locale, hide_adult=bool(profile.hide_adult),
    ))


@router.delete("/series/{tmdb_id}")
async def unfollow_series(tmdb_id: TmdbId, up: Member, db: Db):
    await follows.unfollow_series(db, up[0].id, tmdb_id)
    return {"success": True}


@router.get("/releases")
async def awaited_films(up: Member, db: Db, locale: Locale):
    user, profile = up
    return {"items": await follows.list_reminders(
        db, user.id, locale=locale, hide_adult=bool(profile.hide_adult),
    )}


@router.post("/releases/{tmdb_id}")
@limiter.shared_limit("30/minute", scope="follow-title", key_func=portal_user_or_ip_key)
async def wait_for_film(tmdb_id: TmdbId, request: Request, up: Member, db: Db, locale: Locale):
    user, profile = up
    return await _keep(follows.remind_of_release(
        db, user.id, tmdb_id, locale=locale, hide_adult=bool(profile.hide_adult),
    ))


@router.delete("/releases/{tmdb_id}")
async def stop_waiting(tmdb_id: TmdbId, up: Member, db: Db):
    await follows.stop_reminding(db, up[0].id, tmdb_id)
    return {"success": True}
