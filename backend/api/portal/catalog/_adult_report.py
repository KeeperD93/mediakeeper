"""Report a title the automatic adult-content nets let through."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api._portal_admin_users_helpers import client_ip, client_ua
from api.portal.deps import get_current_profile
from constants.adult_marks import ERR_TITLE_UNAVAILABLE, ERR_TOO_MANY_PENDING
from constants.db_limits import MAX_DB_INT
from core.database import get_db
from core.rate_limit import limiter, portal_user_or_ip_key
from core.security import has_backoffice_access
from models.portal.profile import UserProfile
from models.user import User
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.adult_marks import confirm_title, report_title

router = APIRouter()

_HTTP_STATUS_OF_ERROR = {ERR_TOO_MANY_PENDING: 409, ERR_TITLE_UNAVAILABLE: 503}


class AdultReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tmdb_id: int = Field(..., ge=1, le=MAX_DB_INT)
    media_type: str = Field(..., pattern="^(movie|tv)$")


@router.post("/adult-report")
@limiter.limit("10/minute", key_func=portal_user_or_ip_key)
async def report_adult_title(
    data: AdultReport,
    request: Request,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """A member's report waits for an admin; an admin's own one is applied at once."""
    user, profile = up
    if profile.role == ROLE_ADMIN:
        result = await confirm_title(
            db, admin_user_id=user.id, tmdb_id=data.tmdb_id, media_type=data.media_type,
            may_overrule=has_backoffice_access(
                user.username, user.hashed_password, is_active=user.is_active,
            ),
            ip=client_ip(request), user_agent=client_ua(request),
        )
    else:
        result = await report_title(
            db, user_id=user.id, tmdb_id=data.tmdb_id, media_type=data.media_type,
        )
    if error := result.get("error"):
        raise HTTPException(status_code=_HTTP_STATUS_OF_ERROR[error], detail=error)
    return result
