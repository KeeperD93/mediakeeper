"""Keeps the gestures of an admin out of a recalculation of everybody's trophies and XP."""
from collections.abc import AsyncIterator

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import get_current_user
from constants.full_recalc import RECALCULATION_RUNNING
from core.database import get_db
from services.portal.recalc_lock import outside_recalculation


async def no_recalculation(request: Request, db: AsyncSession = Depends(get_db)) -> AsyncIterator[None]:
    """For the routes that give or take trophies, XP or plays: refused during a recalculation, that waits
    for them in turn. Reading is always allowed. Listed after the one that asks who is there."""
    if request.method == "GET":
        yield
        return
    async with outside_recalculation(db) as is_free:
        if not is_free:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=RECALCULATION_RUNNING)
        yield


# For a route of the backoffice.
OUTSIDE_RECALCULATION = [Depends(get_current_user), Depends(no_recalculation)]
