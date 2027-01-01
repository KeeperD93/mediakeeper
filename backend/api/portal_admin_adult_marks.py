"""Admin queue of the titles reported as adult: list, confirm, reject, undo.

Protected by the backoffice session (``get_current_user``), like the rest of
the admin tooling. Mounted under ``/api/portal/admin/adult-marks``.
"""
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api._portal_admin_users_helpers import client_ip, client_ua
from api.auth import get_current_user, require_csrf
from constants.adult_marks import (
    DECISION_PATTERN,
    ERR_MARK_ALREADY_REVIEWED,
    ERR_MARK_NOT_FOUND,
    MARK_PENDING,
    STATUS_PATTERN,
)
from constants.db_limits import MAX_DB_INT
from core.database import get_db
from models.user import User
from services.portal.adult_marks import decide_mark
from services.portal.adult_marks_queue import list_marks, pending_summary

router = APIRouter(prefix="/api/portal/admin/adult-marks", tags=["portal-admin-adult-marks"])

_HTTP_STATUS_OF_ERROR = {ERR_MARK_NOT_FOUND: 404, ERR_MARK_ALREADY_REVIEWED: 409}


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(..., pattern=DECISION_PATTERN)
    # What the admin saw when they clicked: a row changed since is refused.
    expected: str = Field(..., pattern=STATUS_PATTERN)


@router.get("")
async def get_adult_marks(
    status: str = Query(MARK_PENDING, pattern=STATUS_PATTERN),
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """One tab of the queue, latest first."""
    return {"items": await list_marks(db, status)}


@router.get("/pending")
async def get_pending_summary(
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """How many titles wait, for the single line of the admin bell."""
    return await pending_summary(db)


@router.patch("/{mark_id}")
async def patch_adult_mark(
    data: Decision,
    request: Request,
    mark_id: int = Path(..., ge=1, le=MAX_DB_INT),
    _csrf: None = Depends(require_csrf),
    admin: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Confirm or reject a title, whatever it was decided before."""
    error = await decide_mark(
        db, mark_id, status=data.status, expected=data.expected,
        admin_user_id=admin.id, ip=client_ip(request), user_agent=client_ua(request),
    )
    if error:
        raise HTTPException(status_code=_HTTP_STATUS_OF_ERROR[error], detail=error)
    return {"status": data.status}
