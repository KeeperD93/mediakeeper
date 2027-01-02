"""Admin debug: recalculate the trophies and the XP of every member on their whole history.

Mounted under ``/api/portal/admin/debug/full-recalc``, admin role only. Each of the three works goes on behind the
answer: ``GET`` tells how far it is, and why it was refused if it was. Apart from the other gestures of the debug page,
that wait for the end of a recalculation: this is the one they wait for.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from api._moments import CalendarDate
from api._portal_admin_users_helpers import client_ip, client_ua
from api.portal.deps import require_admin
from constants.full_recalc import NO_SIMULATION
from core.database import get_db
from core.datetimes import to_utc
from models.portal.profile import UserProfile
from models.user import User
from services.portal import full_recalc

router = APIRouter(prefix="/admin/debug/full-recalc", tags=["portal-admin-debug"], dependencies=[Depends(require_admin)])


# Of UTC, whatever zone it comes in: written as it is in the journal, it names the recalculation there.
type Moment = Annotated[CalendarDate, AfterValidator(to_utc)]


class KeptTrophy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int
    achievement_id: str = Field(..., min_length=1, max_length=120)


class FullRecalcApply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The moment and the plan of the simulation.
    as_of: Moment
    plan: str = Field(..., min_length=1, max_length=64)
    # What it takes back and the admin leaves.
    keep: list[KeptTrophy] = Field([], max_length=10_000)


class FullRecalcUndo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: Moment


def _asked(request: Request, admin: tuple[User, UserProfile] = Depends(require_admin)) -> full_recalc.Asked:
    return full_recalc.Asked(admin[0].id, client_ip(request), client_ua(request))


def _refused(refusal: full_recalc.FullRecalcRefused) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=refusal.code)


@router.get("")
async def full_recalc_status(db: AsyncSession = Depends(get_db)):
    return await full_recalc.load_status(db)


@router.get("/readiness")
async def full_recalc_readiness(db: AsyncSession = Depends(get_db)):
    """What it lacks to see everything, line by line."""
    return await full_recalc.load_readiness(db)


@router.get("/simulation")
async def full_recalc_simulation():
    """What the last simulation found, until it is applied, or something undone, or the server restarted."""
    found = full_recalc.last_simulation()
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_SIMULATION)
    return Response(found, media_type="application/json")


@router.post("/simulate", status_code=status.HTTP_202_ACCEPTED)
async def simulate_full_recalc_route(db: AsyncSession = Depends(get_db)):
    try:
        await full_recalc.start_simulation()
    except full_recalc.FullRecalcRefused as refusal:
        raise _refused(refusal) from refusal
    return await full_recalc.load_status(db)


@router.post("/apply", status_code=status.HTTP_202_ACCEPTED)
async def apply_full_recalc_route(
    body: FullRecalcApply, asked: full_recalc.Asked = Depends(_asked), db: AsyncSession = Depends(get_db),
):
    keep = [(one.user_id, one.achievement_id) for one in body.keep]
    try:
        await full_recalc.start_application(db, as_of=body.as_of, plan=body.plan, keep=keep, asked=asked)
    except full_recalc.FullRecalcRefused as refusal:
        raise _refused(refusal) from refusal
    return await full_recalc.load_status(db)


@router.post("/undo", status_code=status.HTTP_202_ACCEPTED)
async def undo_full_recalc_route(
    body: FullRecalcUndo, asked: full_recalc.Asked = Depends(_asked), db: AsyncSession = Depends(get_db),
):
    try:
        await full_recalc.start_undoing(db, as_of=body.as_of, asked=asked)
    except full_recalc.FullRecalcRefused as refusal:
        raise _refused(refusal) from refusal
    return await full_recalc.load_status(db)
