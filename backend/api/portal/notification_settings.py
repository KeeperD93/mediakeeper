"""Portal endpoints for a member's notification choices: read them, set them."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal.deps import get_current_profile
from core.database import get_db
from core.rate_limit import limiter, portal_user_or_ip_key
from core.security import has_backoffice_access
from models.portal.profile import UserProfile
from models.user import User
from services.portal import notification_prefs as prefs

router = APIRouter(prefix="/notification-settings", tags=["portal-notification-settings"])

# A body never has more to say than the catalogue holds lines, and a key is a
# notification type, not free text.
_MAX_SITUATIONS = 64
_MAX_KIND_LENGTH = 64


class Choices(BaseModel):
    """The lines a member is setting, each to on or off."""

    model_config = ConfigDict(extra="forbid")
    situations: dict[str, bool] = Field(..., max_length=_MAX_SITUATIONS)


async def _state(db: AsyncSession, user: User, profile: UserProfile) -> dict:
    return {
        "families": await prefs.state_of(db, user.id, profile.role, backoffice=_backoffice(user)),
    }


def _backoffice(user: User) -> bool:
    return has_backoffice_access(user.username, user.hashed_password, is_active=user.is_active)


@router.get("")
async def read_choices(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Every line this member is shown, by family, with the state it reads in."""
    user, profile = up
    return await _state(db, user, profile)


@router.patch("")
# One call for each box moved: room for a hand going down the whole list.
@limiter.limit("60/minute", key_func=portal_user_or_ip_key)
async def set_choices(
    request: Request,
    data: Choices,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Set the lines the body names; the others keep the state they had.

    Refuses the whole body when it names a line this member may not set — one
    the catalogue does not hold, one their role is not shown, or one locked on
    for everyone — rather than saving part of it and leaving them to guess.
    """
    user, profile = up
    if any(len(kind) > _MAX_KIND_LENGTH for kind in data.situations):
        raise HTTPException(status_code=400, detail="invalid_situation")
    if prefs.unsettable(data.situations, profile.role, backoffice=_backoffice(user)):
        raise HTTPException(status_code=400, detail="invalid_situation")

    await prefs.save_choices(db, user.id, data.situations)
    return await _state(db, user, profile)
