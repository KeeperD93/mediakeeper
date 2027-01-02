"""Reading and answering the polls of the portal. The reply to an answer is the same whatever it is,
and nothing of an answer is logged."""
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal._poll_refusals import nothing_of_it_logged, told_to_the_client
from api.portal.deps import get_current_profile, get_request_lang
from constants.db_limits import MAX_DB_INT
from constants.polls import ANSWER_MAX_CHARS, MAX_OPTIONS, POLL_ANOTHER_ACCOUNT
from core.database import get_db
from core.rate_limit import limiter, portal_user_or_ip_key
from models.portal.profile import UserProfile
from models.user import User
from services.portal import polls
from services.portal.achievements import (
    BESIDE_WATCHING,
    safe_check_all_achievements_in_new_session,
)
from services.portal.daily_digest_cache import invalidate_cache

router = APIRouter(prefix="/polls", tags=["portal-polls"])

Member = Annotated[tuple[User, UserProfile], Depends(get_current_profile)]
Db = Annotated[AsyncSession, Depends(get_db)]
PollId = Annotated[int, Path(ge=1, le=MAX_DB_INT)]
# Drawn by the browser, one for each account: 128 bits. In the body only, addresses end up in logs.
DeviceKey = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


class PollAnswerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Whose page it was written on: a page left open does not know that somebody else signed in from another tab.
    member: int
    revision: int
    # Places in the options; the answer to write comes right after the last of them.
    picks: list[int] = Field(min_length=1, max_length=MAX_OPTIONS + 1)
    text: str | None = Field(None, max_length=ANSWER_MAX_CHARS)
    key: DeviceKey | None = None


class OwnAnswerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: DeviceKey


# Each open page asks again every half minute: counted by member, or a household behind one address
# would run out.
@router.get("")
@limiter.limit("60/minute", key_func=portal_user_or_ip_key)
async def list_polls(request: Request, up: Member, db: Db):
    user, profile = up
    return {"items": await polls.list_polls(db, user.id, profile.role), "member": user.id}


@router.get("/history")
@limiter.limit("60/minute", key_func=portal_user_or_ip_key)
async def list_past_polls(
    request: Request, up: Member, db: Db, cursor: str | None = None, limit: Annotated[int, Query(ge=1, le=50)] = 20,
):
    return await polls.list_past_polls(db, up[1].role, cursor, limit)


@router.get("/{poll_id}/answers")
@limiter.shared_limit("60/minute", scope="poll-read", key_func=portal_user_or_ip_key)
async def read_answers(
    poll_id: PollId, request: Request, up: Member, db: Db,
    pick: Annotated[int, Query(ge=0, le=MAX_OPTIONS)],
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
    lang: str = Depends(get_request_lang),
):
    async with told_to_the_client(db):
        return await polls.read_answers(db, up[1].role, poll_id, pick, page=page, lang=lang)


@router.post("/{poll_id}/answer")
@limiter.shared_limit("30/minute", scope="poll-answer", key_func=portal_user_or_ip_key)
async def answer_poll(
    poll_id: PollId, request: Request, body: PollAnswerBody, up: Member, db: Db, background_tasks: BackgroundTasks,
):
    user_id = up[0].id
    async with told_to_the_client(db), nothing_of_it_logged():
        if body.member != user_id:
            raise polls.PollRefused(POLL_ANOTHER_ACCOUNT)
        xp = await polls.answer_poll(
            db, user_id, poll_id, revision=body.revision, picks=body.picks, text=body.text, key=body.key,
        )
    # Nothing is paid here when the names are kept from somebody: a trophy shows in the activity feed,
    # with its time, and would name whoever just answered. It then comes with what they do next.
    if xp:
        invalidate_cache(user_id)  # the digest shows the level
        background_tasks.add_task(safe_check_all_achievements_in_new_session, user_id, "poll_answered", only=BESIDE_WATCHING)
    return {"ok": True, "xp": xp}


@router.post("/{poll_id}/mine")
@limiter.shared_limit("60/minute", scope="poll-read", key_func=portal_user_or_ip_key)
async def own_anonymous_answer(poll_id: PollId, request: Request, body: OwnAnswerBody, up: Member, db: Db):
    user, profile = up
    async with told_to_the_client(db), nothing_of_it_logged():
        return await polls.own_anonymous_answer(db, user.id, profile.role, poll_id, body.key)
