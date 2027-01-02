"""Portal news endpoints."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession

from constants.portal_content import NEWS_HTML_MAX_CHARS
from core.database import get_db
from models.user import User
from models.portal.profile import UserProfile
from api._moments import CalendarDate
from api.portal.deps import get_current_profile, require_admin
from services.portal import news as news_svc
from services.portal import news_audience, news_content

logger = logging.getLogger("mediakeeper.portal.news")

router = APIRouter(prefix="/news", tags=["portal-news"])


class CreateNews(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=300)
    content: str = Field(..., min_length=1, max_length=NEWS_HTML_MAX_CHARS)
    image_url: Optional[str] = Field(None, max_length=500)
    type: str = Field("announcement", pattern="^(announcement|additions|maintenance|event|other)$")
    pinned: bool = False
    notify_discord: bool = False
    reactions_enabled: bool = True
    start_at: Optional[CalendarDate] = None
    end_at: Optional[CalendarDate] = None


class UpdateNews(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = Field(None, min_length=1, max_length=300)
    content: Optional[str] = Field(None, min_length=1, max_length=NEWS_HTML_MAX_CHARS)
    image_url: Optional[str] = Field(None, max_length=500)
    type: Optional[str] = Field(None, pattern="^(announcement|additions|maintenance|event|other)$")
    pinned: Optional[bool] = None
    # Left out, nothing changes: only what is sent is read.
    reactions_enabled: bool = True
    start_at: Optional[CalendarDate] = None
    end_at: Optional[CalendarDate] = None

    @field_validator("title", "content", "type", "pinned")
    @classmethod
    def _never_emptied(cls, value: str | bool | None) -> str | bool:
        """Left out, it stays as it is: sent empty, there would be no news left."""
        if value is None:
            raise ValueError("required")
        return value


class PreviewNews(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(..., max_length=NEWS_HTML_MAX_CHARS)


@router.get("")
async def list_news(
    cursor: Optional[str] = None,
    limit: int = Query(20, ge=1, le=50),
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    return await news_svc.list_news(db, cursor, limit, respect_schedule=True)


@router.get("/admin")
async def list_news_admin(
    past: bool | None = None,
    cursor: Optional[str] = None,
    limit: int = Query(20, ge=1, le=50),
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin list — bypasses the schedule filter so future/expired posts stay visible."""
    page = await news_svc.list_news(db, cursor, limit, respect_schedule=False, past=past)
    return {**page, "items": await news_audience.with_stats(db, page["items"])}


@router.get("/unread")
async def get_unread(
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    user, _ = up
    items = await news_svc.get_unread_news(db, user.id)
    return {"items": items}


@router.post("/read/{news_id}")
async def mark_read(
    # PostgreSQL INTEGER range: a larger id would fail in the query instead of a 404.
    news_id: int = Path(ge=1, le=2_147_483_647),
    dismissed: bool = Query(False),
    up: tuple[User, UserProfile] = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    user, _ = up
    result = await news_svc.mark_news_read(db, news_id, user.id, dismissed)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.post("")
async def create_news(
    data: CreateNews,
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user, _ = admin
    try:
        return await news_svc.create_news(db, user.id, data.model_dump())
    except news_svc.NewsInputError as exc:
        logger.warning("[NEWS] create rejected: %s", exc)
        raise HTTPException(status_code=400, detail=exc.code) from exc


@router.post("/preview")
async def preview_news(
    data: PreviewNews,
    admin: tuple[User, UserProfile] = Depends(require_admin),
):
    """The text as the members would get it. Nothing is stored."""
    try:
        return {"content": news_content.content_html(news_content.clean_content(data.content))}
    except news_svc.NewsInputError as exc:
        logger.info("[NEWS] preview rejected: %s", exc)
        raise HTTPException(status_code=400, detail=exc.code) from exc


@router.put("/{news_id}")
async def update_news(
    news_id: int,
    data: UpdateNews,
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    try:
        result = await news_svc.update_news(db, news_id, data.model_dump(exclude_unset=True))
    except news_svc.NewsInputError as exc:
        logger.warning("[NEWS] update of #%s rejected: %s", news_id, exc)
        raise HTTPException(status_code=400, detail=exc.code) from exc
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.delete("/{news_id}")
async def delete_news(
    news_id: int,
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await news_svc.delete_news(db, news_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result
