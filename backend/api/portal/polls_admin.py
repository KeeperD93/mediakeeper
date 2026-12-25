"""Running the polls, from the news tab of the portal administration: admin role only.

Each change is traced with the number and the question of the poll, never with an answer.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from api._portal_admin_users_helpers import client_ip, client_ua
from api.portal._poll_refusals import nothing_of_it_logged, told_to_the_client
from api.portal.deps import require_admin
from constants.adult_marks import MAX_DB_INT
from constants.polls import (
    ANSWER_MAX_CHARS,
    DESCRIPTION_MAX_CHARS,
    MAX_OPTIONS,
    OPTION_MAX_CHARS,
    QUESTION_MAX_CHARS,
    PollAudience,
    PollHours,
    ResultDays,
)
from core.database import get_db
from core.rate_limit import limiter, portal_user_or_ip_key
from models.portal.profile import UserProfile
from models.user import User
from services.portal import polls
from services.portal.admin_users_audit import record_audit
from services.portal.admin_users_constants import (
    ACTION_POLL_ANSWER_REMOVED,
    ACTION_POLL_CLOSED,
    ACTION_POLL_CORRECTED,
    ACTION_POLL_CREATED,
    ACTION_POLL_DELETED,
)

router = APIRouter(prefix="/polls", tags=["portal-polls"])

Admin = Annotated[tuple[User, UserProfile], Depends(require_admin)]
Db = Annotated[AsyncSession, Depends(get_db)]
PollId = Annotated[int, Path(ge=1, le=MAX_DB_INT)]
OptionLabel = Annotated[str, StringConstraints(max_length=OPTION_MAX_CHARS)]


class PollContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=QUESTION_MAX_CHARS)
    description: str | None = Field(None, max_length=DESCRIPTION_MAX_CHARS)
    options: list[OptionLabel] = Field(default_factory=list, max_length=MAX_OPTIONS)
    free_text: bool = False
    multiple: bool = False


class PollCreate(PollContent):
    hours: PollHours
    audience: PollAudience
    anonymous: bool
    results_visible: bool
    names_visible: bool
    result_days: ResultDays | None = None


class PollCorrection(PollContent):
    revision: int


class WrittenText(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=ANSWER_MAX_CHARS)


async def _save(
    db: AsyncSession, request: Request, admin_user_id: int, action: str, poll_id: int, question: str,
    *, changed: bool = True,
) -> None:
    """Commit the change with its trace. Nothing to trace when it was already made."""
    if changed:
        await record_audit(
            db, admin_user_id=admin_user_id, target_user_id=None, action=action,
            payload={"poll_id": poll_id, "question": question},
            ip=client_ip(request), user_agent=client_ua(request), commit=False,
        )
    await db.commit()


@router.get("/admin")
async def list_polls_to_manage(
    _: Admin, db: Db, cursor: str | None = None, limit: Annotated[int, Query(ge=1, le=50)] = 20,
):
    return await polls.list_polls_to_manage(db, cursor, limit)


@router.post("")
@limiter.shared_limit("20/minute", scope="poll-create", key_func=portal_user_or_ip_key)
async def create_poll(request: Request, body: PollCreate, admin: Admin, db: Db):
    author_id = admin[0].id
    async with told_to_the_client(db):
        poll = await polls.create_poll(db, author_id, body.model_dump())
        await _save(db, request, author_id, ACTION_POLL_CREATED, poll.id, poll.question)
    return {"id": poll.id}


@router.put("/{poll_id}")
async def correct_poll(poll_id: PollId, request: Request, body: PollCorrection, admin: Admin, db: Db):
    async with told_to_the_client(db):
        poll, changed = await polls.correct_poll(db, poll_id, body.revision, body.model_dump())
        await _save(db, request, admin[0].id, ACTION_POLL_CORRECTED, poll_id, poll.question, changed=changed)
    return {"revision": poll.revision}


@router.post("/{poll_id}/close")
async def close_poll(poll_id: PollId, request: Request, admin: Admin, db: Db):
    async with told_to_the_client(db):
        poll, closed = await polls.close_poll(db, poll_id)
        await _save(db, request, admin[0].id, ACTION_POLL_CLOSED, poll_id, poll.question, changed=closed)
    return {"success": True}


@router.delete("/{poll_id}")
async def delete_poll(poll_id: PollId, request: Request, admin: Admin, db: Db):
    async with told_to_the_client(db):
        question = await polls.delete_poll(db, poll_id)
        await _save(db, request, admin[0].id, ACTION_POLL_DELETED, poll_id, question)
    return {"success": True}


@router.post("/{poll_id}/answers/remove")
async def remove_text(poll_id: PollId, request: Request, body: WrittenText, admin: Admin, db: Db):
    async with told_to_the_client(db), nothing_of_it_logged():
        question = await polls.remove_text(db, poll_id, body.text)
        await _save(db, request, admin[0].id, ACTION_POLL_ANSWER_REMOVED, poll_id, question)
    return {"success": True}
