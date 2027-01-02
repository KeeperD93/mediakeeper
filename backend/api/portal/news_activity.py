"""Seeing, opening and reacting to the news, and who did, for the administrators.

What a member gets back never names nor counts anybody but by smiley.
"""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal.deps import get_current_profile, get_request_lang, require_admin
from constants.db_limits import MAX_DB_INT
from constants.news_activity import (
    NEWS_ANOTHER_ACCOUNT,
    NEWS_NOT_FOUND,
    NewsAudience,
    NewsReaction,
)
from core.database import get_db
from core.rate_limit import limiter, portal_user_or_ip_key
from models.portal.profile import UserProfile
from models.user import User
from services.portal import news_activity, news_audience

router = APIRouter(prefix="/news", tags=["portal-news"])

Member = Annotated[tuple[User, UserProfile], Depends(get_current_profile)]
Admin = Annotated[tuple[User, UserProfile], Depends(require_admin)]
Db = Annotated[AsyncSession, Depends(get_db)]
NewsId = Annotated[int, Path(ge=1, le=MAX_DB_INT)]


class PageBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Whose page it is: left open, it does not know that somebody else signed in from another tab.
    member: int

    def must_be_of(self, user: User) -> None:
        if self.member != user.id:
            raise news_activity.NewsRefused(NEWS_ANOTHER_ACCOUNT)


class SeenBody(PageBody):
    # Those of one window, or of one page of the history.
    news: list[Annotated[int, Field(ge=1, le=MAX_DB_INT)]] = Field(min_length=1, max_length=50)


class ReactionBody(PageBody):
    # Where to end, ``null`` for none: not a switch, which the same click sent twice would turn back.
    reaction: NewsReaction | None


@asynccontextmanager
async def _told_to_the_client(db: AsyncSession) -> AsyncIterator[None]:
    """A refusal gives back the news the service held."""
    try:
        yield
    except news_activity.NewsRefused as refusal:
        await db.rollback()
        raise HTTPException(404 if refusal.code == NEWS_NOT_FOUND else 409, refusal.code) from refusal


@router.get("/history")
@limiter.limit("60/minute", key_func=portal_user_or_ip_key)
async def list_history(
    request: Request, up: Member, db: Db, cursor: str | None = None, limit: Annotated[int, Query(ge=1, le=50)] = 20,
):
    user_id = up[0].id
    return {**await news_activity.list_history(db, user_id, cursor, limit), "member": user_id}


# Room for who catches up on the history, one news after the other.
@router.post("/seen")
@limiter.shared_limit("60/minute", scope="news-read", key_func=portal_user_or_ip_key)
async def note_seen(request: Request, body: SeenBody, up: Member, db: Db):
    async with _told_to_the_client(db):
        body.must_be_of(up[0])
        await news_activity.note_seen(db, body.news, up[0].id)
    return {"success": True}


@router.post("/{news_id}/opened")
@limiter.shared_limit("60/minute", scope="news-read", key_func=portal_user_or_ip_key)
async def note_opened(news_id: NewsId, request: Request, body: PageBody, up: Member, db: Db):
    async with _told_to_the_client(db):
        body.must_be_of(up[0])
        await news_activity.note_opened(db, news_id, up[0].id)
    return {"success": True}


@router.put("/{news_id}/reaction")
@limiter.shared_limit("30/minute", scope="news-react", key_func=portal_user_or_ip_key)
async def react(news_id: NewsId, request: Request, body: ReactionBody, up: Member, db: Db):
    async with _told_to_the_client(db):
        body.must_be_of(up[0])
        return {"reactions": await news_activity.react(db, news_id, up[0].id, body.reaction)}


@router.get("/{news_id}/audience")
async def read_audience(
    news_id: NewsId, _: Admin, db: Db,
    show: NewsAudience = "seen",
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
    lang: str = Depends(get_request_lang),
):
    async with _told_to_the_client(db):
        return await news_audience.list_audience(db, news_id, show, page=page, lang=lang)
