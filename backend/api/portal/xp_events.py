"""Admin endpoints for XP boost events (Christmas double-XP, etc.)."""
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal.deps import require_admin
from core.database import get_db
from services.portal import xp_boost as svc
from services.portal.xp import WATCH_XP_ACTIONS

router = APIRouter(prefix="/admin/xp-events", tags=["portal-admin"])

# More libraries than any Emby server holds; the payload stays bounded all the same.
MAX_BOOST_LIBRARIES = 50
# The actions a library bonus can pay: a sign-in or a request has no library.
WATCH_ACTIONS = frozenset(WATCH_XP_ACTIONS.values())

# Worded by the bonus screen (portal.admin.xpEvents.errors).
ENDS_BEFORE_START = "ends_before_start"

LibraryId = Annotated[str, StringConstraints(min_length=1, max_length=100)]


class TitleCriteria(BaseModel):
    """Which titles an event covers. Empty lists mean every title."""

    model_config = ConfigDict(extra="forbid")
    libraries: list[LibraryId] = Field(default_factory=list, max_length=MAX_BOOST_LIBRARIES)


class XpEventPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)
    multiplier: float = Field(2.0, gt=0, le=20)
    starts_at: datetime
    ends_at: datetime
    action_filter: str | None = Field(None, max_length=500)
    title_criteria: TitleCriteria | None = None
    enabled: bool = True


class XpEventUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)
    multiplier: float | None = Field(None, gt=0, le=20)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    action_filter: str | None = Field(None, max_length=500)
    title_criteria: TitleCriteria | None = None
    enabled: bool | None = None


def _check_watchable(action_filter: str | None, libraries: list[str] | None) -> None:
    """An event limited to libraries only ever pays watched titles: an action filter
    that holds none would make it pay nothing at all."""
    if not libraries or not action_filter:
        return
    actions = {action.strip() for action in action_filter.split(",") if action.strip()}
    if not actions & WATCH_ACTIONS:
        raise HTTPException(400, "a library needs a watch action in action_filter")


@router.get("")
async def list_xp_events(db: AsyncSession = Depends(get_db), _=Depends(require_admin)):
    return {"items": await svc.list_events(db)}


@router.get("/libraries")
async def list_boost_libraries(db: AsyncSession = Depends(get_db), _=Depends(require_admin)):
    """The libraries an event can be limited to, as the admin form lists them."""
    return {"items": await svc.boost_libraries(db)}


@router.post("")
async def create_xp_event(
    body: XpEventPayload,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    if body.ends_at <= body.starts_at:
        raise HTTPException(400, ENDS_BEFORE_START)
    _check_watchable(body.action_filter, body.title_criteria.libraries if body.title_criteria else None)
    return await svc.create_event(db, body.model_dump())


@router.put("/{event_id}")
async def update_xp_event(
    event_id: int,
    body: XpEventUpdate,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    # An absent criterion is left as it stands, so an editor that knows nothing of the
    # libraries cannot drop them; an empty list is how they are cleared. The check needs
    # the pair as it will stand, hence the stored side of whichever field is left out.
    stored = await svc.get_event(db, event_id)
    if stored is None:
        raise HTTPException(404, "Event not found")
    sent = body.model_dump(exclude_unset=True)
    libraries = (
        body.title_criteria.libraries if body.title_criteria
        else None if "title_criteria" in sent
        else (stored.title_criteria or {}).get("libraries")
    )
    _check_watchable(sent.get("action_filter", stored.action_filter), libraries)
    payload = {
        k: v for k, v in body.model_dump().items()
        if v is not None or k in ("description", "action_filter")
    }
    if "title_criteria" in sent:
        payload["title_criteria"] = sent["title_criteria"]
    try:
        result = await svc.update_event(db, event_id, payload)
    except ValueError as e:
        raise HTTPException(400, ENDS_BEFORE_START) from e
    if result is None:
        raise HTTPException(404, "Event not found")
    return result


@router.delete("/{event_id}")
async def delete_xp_event(
    event_id: int,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_admin),
):
    if not await svc.delete_event(db, event_id):
        raise HTTPException(404, "Event not found")
    return {"ok": True}
