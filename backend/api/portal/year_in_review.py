"""The signed-in member's own year in figures, and their rival of it. Nothing in the request can name anybody else."""
from datetime import MAXYEAR
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal.deps import get_current_profile
from core.database import get_db
from core.i18n import get_request_locale
from models.portal.profile import UserProfile
from models.user import User
from services.portal.year_in_review import (
    EARLIEST_YEAR,
    get_rival,
    get_year_in_review,
    looked_back,
)

router = APIRouter(prefix="/year-in-review", tags=["portal-year-in-review"])


class LookedBack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: int = Field(ge=EARLIEST_YEAR, lt=MAXYEAR)


@router.get("")
async def year_in_review(
    up: Annotated[tuple[User, UserProfile], Depends(get_current_profile)],
    db: Annotated[AsyncSession, Depends(get_db)],
    locale: Annotated[str, Depends(get_request_locale)],
    year: Annotated[int | None, Query(ge=EARLIEST_YEAR, lt=MAXYEAR)] = None,
):
    """404 for a year the member watched nothing in, the ones to come included."""
    user, profile = up
    review = await get_year_in_review(db, user, profile, year, lang=locale)
    if review is None:
        raise HTTPException(status_code=404, detail="year_not_found")
    return review


@router.get("/rival")
async def year_rival(
    up: Annotated[tuple[User, UserProfile], Depends(get_current_profile)],
    db: Annotated[AsyncSession, Depends(get_db)],
    locale: Annotated[str, Depends(get_request_locale)],
    year: Annotated[int, Query(ge=EARLIEST_YEAR, lt=MAXYEAR)],
):
    """404 when nobody was, or when nobody whose profile can still be opened was: the same answer."""
    user, profile = up
    rival = await get_rival(db, user, profile, year, lang=locale)
    if rival is None:
        raise HTTPException(status_code=404, detail="rival_not_found")
    return rival


@router.post("/seen")
async def year_seen(
    data: LookedBack,
    up: Annotated[tuple[User, UserProfile], Depends(get_current_profile)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """The member saw that year to its end: their profile page stops inviting to it."""
    user, _ = up
    await looked_back(db, user.id, data.year)
    return {"success": True}
