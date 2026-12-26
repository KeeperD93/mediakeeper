"""How a refused poll or answer reaches the client."""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from constants.polls import (
    POLL_ALREADY_OPEN,
    POLL_ANOTHER_ACCOUNT,
    POLL_ANSWER_FAILED,
    POLL_ANSWERED_ELSEWHERE,
    POLL_CHANGED,
    POLL_HAS_ANSWERS,
    POLL_NOT_FOUND,
    POLL_OVER,
    POLL_TEXT_NOT_FOUND,
    POLL_TOO_MANY_OPEN,
)
from services.portal.polls import PollRefused

logger = logging.getLogger("mediakeeper.portal.polls")

_HTTP_STATUS_OF_CODE = {
    POLL_NOT_FOUND: 404,
    POLL_TEXT_NOT_FOUND: 404,
    POLL_ALREADY_OPEN: 409,
    POLL_ANOTHER_ACCOUNT: 409,
    POLL_ANSWERED_ELSEWHERE: 409,
    POLL_CHANGED: 409,
    POLL_HAS_ANSWERS: 409,
    POLL_OVER: 409,
    POLL_TOO_MANY_OPEN: 409,
}


@asynccontextmanager
async def told_to_the_client(db: AsyncSession) -> AsyncIterator[None]:
    """A refusal gives back the rows the service held. An invalid input is a 400."""
    try:
        yield
    except PollRefused as refusal:
        await db.rollback()
        raise HTTPException(_HTTP_STATUS_OF_CODE.get(refusal.code, 400), refusal.code) from refusal


@asynccontextmanager
async def nothing_of_it_logged() -> AsyncIterator[None]:
    """The text of a database error holds what was read or written, here the answers and whose they are:
    the general handler would log it whole."""
    try:
        yield
    except SQLAlchemyError as exc:
        logger.error("[POLLS] the database failed around an answer: %s", type(getattr(exc, "orig", None) or exc).__name__)
        # ``from None``: whatever fails next would log this error as its origin.
        raise HTTPException(500, POLL_ANSWER_FAILED) from None
