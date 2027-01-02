"""Seasonal events + watch parties (community challenges)."""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from api._moments import CalendarDate
from api.portal.deps import get_current_profile, require_admin
from core.database import get_db
from core.datetimes import require_aware_utc
from core.rate_limit import limiter, portal_user_or_ip_key
from models.portal.achievement import Achievement
from models.portal.profile import UserProfile
from models.user import User
from services.portal import events as events_svc

router = APIRouter()


class CreateEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field("", max_length=2000)
    start_date: CalendarDate
    end_date: CalendarDate
    genre_filter: Optional[list[int]] = Field(None, max_length=100)
    target_count: int = Field(10, ge=1, le=1000)
    badge_id: Optional[str] = None

    @field_validator("start_date", "end_date")
    @classmethod
    def _dates_must_be_aware(cls, value: datetime) -> datetime:
        return require_aware_utc(value)

    @model_validator(mode="after")
    def _window_not_inverted(self) -> "CreateEvent":
        if self.end_date <= self.start_date:
            raise ValueError("end_date_must_be_after_start_date")
        return self


class CreateParty(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(..., min_length=1, max_length=300)
    tmdb_id: Optional[int] = None
    media_type: Optional[str] = Field(None, pattern="^(movie|tv)$")
    scheduled_at: CalendarDate
    max_participants: int = Field(20, ge=2, le=100)

    @field_validator("scheduled_at")
    @classmethod
    def _scheduled_at_must_be_aware(cls, value: datetime) -> datetime:
        return require_aware_utc(value)


# ── Seasonal events ──

@router.get("/seasonal")
async def active_events(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await events_svc.get_active_events(db)}


@router.get("/seasonal/{event_id}/progress")
async def event_progress(
    event_id: int,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    user, _ = up
    return await events_svc.get_event_progress(db, event_id, user.id)


@router.post("/seasonal")
async def create_event(
    data: CreateEvent,
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user, _ = admin
    if data.badge_id is not None and not await db.get(Achievement, data.badge_id):
        raise HTTPException(status_code=404, detail="achievement_not_found")
    return await events_svc.create_seasonal_event(db, user.id, data.model_dump())


# ── Watch parties ──

@router.get("/parties")
async def upcoming_parties(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await events_svc.list_upcoming_parties(db)}


@router.post("/parties")
@limiter.limit("10/minute", key_func=portal_user_or_ip_key)
async def create_party(
    request: Request,
    data: CreateParty,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    user, _ = up
    return await events_svc.create_watch_party(db, user.id, data.model_dump())


@router.post("/parties/{party_id}/join")
async def join_party(
    party_id: int,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    user, _ = up
    result = await events_svc.join_party(db, party_id, user.id)
    if "error" in result:
        code = 404 if result["error"] == "not_found" else 400
        raise HTTPException(status_code=code, detail=result["error"])
    return result


@router.post("/parties/{party_id}/leave")
async def leave_party(
    party_id: int,
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    user, _ = up
    return await events_svc.leave_party(db, party_id, user.id)
