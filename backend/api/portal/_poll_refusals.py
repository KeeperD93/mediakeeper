"""How a refused poll or answer reaches the client."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from constants.polls import (
    POLL_ALREADY_OPEN,
    POLL_CHANGED,
    POLL_HAS_ANSWERS,
    POLL_NOT_FOUND,
    POLL_OVER,
    POLL_TOO_MANY_OPEN,
)
from services.portal.polls import PollRefused

_HTTP_STATUS_OF_CODE = {
    POLL_NOT_FOUND: 404,
    POLL_ALREADY_OPEN: 409,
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
