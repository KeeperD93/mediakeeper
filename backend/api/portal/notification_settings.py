"""Portal endpoints for a member's notification choices, and the hours their phone may be
told: read them, set them."""
import re
from datetime import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, BeforeValidator, ConfigDict, FailFast, Field, StrictBool
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal.deps import get_current_profile
from core.database import get_db
from core.rate_limit import limiter, portal_user_or_ip_key
from core.security import has_backoffice_access
from models.portal.profile import UserProfile
from models.user import User
from services.instance_time import get_instance_zone
from services.portal import notification_prefs as prefs
from services.portal import notification_timing as timings
from services.portal import unlock_window

router = APIRouter(prefix="/notification-settings", tags=["portal-notification-settings"])

# A body never has more to say than the catalogue holds lines, and a key is a
# notification type, not free text.
_MAX_SITUATIONS = 64
_MAX_KIND_LENGTH = 64

_HOUR = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")


def _hour(value: object) -> time:
    """An hour as a time field writes it: no seconds, and no zone, the instance's being
    the only one there is."""
    if not isinstance(value, str) or not _HOUR.fullmatch(value):
        raise ValueError("invalid_hour")
    return time.fromisoformat(value)


Hour = Annotated[time, BeforeValidator(_hour)]


class Choices(BaseModel):
    """The lines a member is setting, each to on or off."""

    model_config = ConfigDict(extra="forbid")
    # The first wrong line is reason enough.
    situations: Annotated[dict[str, bool], FailFast()] = Field(..., max_length=_MAX_SITUATIONS)


class Hours(BaseModel):
    """What a member is setting of their hours; the rest keeps what it holds."""

    model_config = ConfigDict(extra="forbid")
    quiet_enabled: StrictBool | None = None
    quiet_from: Hour | None = None
    quiet_until: Hour | None = None
    summary_enabled: StrictBool | None = None
    summary_at: Hour | None = None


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

    await unlock_window.forget_if_turned_on(db, user.id, data.situations)
    await prefs.save_choices(db, user.id, data.situations)  # commits both
    return await _state(db, user, profile)


async def _hours(db: AsyncSession, timing: timings.Timing) -> dict:
    return {
        "quiet_enabled": timing.quiet_enabled,
        "quiet_from": f"{timing.quiet_from:%H:%M}",
        "quiet_until": f"{timing.quiet_until:%H:%M}",
        "summary_enabled": timing.summary_enabled,
        "summary_at": f"{timing.summary_at:%H:%M}",
        # Whose clock these hours are on, for a member who lives by another one.
        "timezone": getattr(await get_instance_zone(db), "key", "UTC"),
    }


@router.get("/timing")
async def read_hours(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """When this member's phone may be told, on the clock of the instance."""
    user, _ = up
    return await _hours(db, await timings.timing_of(db, user.id))


@router.patch("/timing")
@limiter.limit("60/minute", key_func=portal_user_or_ip_key)
async def set_hours(
    request: Request,
    data: Hours,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    """Set what the body names. Refuses quiet hours that would end as they start."""
    user, _ = up
    timing = await timings.save_timing(db, user.id, data.model_dump(exclude_none=True))
    if timing is None:
        raise HTTPException(status_code=400, detail="quiet_hours_empty")
    return await _hours(db, timing)
