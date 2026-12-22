"""Who watched a title, for the portal's administrators only."""
from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal.deps import get_current_profile, get_request_lang
from constants.adult_marks import MAX_DB_INT
from core.database import get_db
from core.errors import CodedError
from models.portal.profile import UserProfile
from models.user import User
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.title_viewers import get_title_viewers

router = APIRouter()


async def _administrator(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
) -> None:
    """The 404 of an unknown title for anybody else, before the title is even looked up:
    the route is no secret, what it knows about a title is."""
    if up[1].role != ROLE_ADMIN:
        raise HTTPException(status_code=404, detail="not_found")


@router.get("/viewers/{media_type}/{tmdb_id}", dependencies=[Depends(_administrator)])
async def title_viewers(
    media_type: str = Path(..., pattern="^(movie|tv)$"),
    tmdb_id: int = Path(..., ge=1, le=MAX_DB_INT),
    db: AsyncSession = Depends(get_db),
    lang: str = Depends(get_request_lang),
):
    """Everyone who started the title: how far, how often, how long, and when last."""
    try:
        return await get_title_viewers(db, media_type, tmdb_id, lang)
    except CodedError as exc:
        raise HTTPException(status_code=503, detail=exc.code) from exc
