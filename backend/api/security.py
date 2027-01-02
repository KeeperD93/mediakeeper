"""Admin security dashboard API — read login attempts, manage blocks."""
import logging
import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from api._moments import CalendarDate
from api.auth import get_current_user
from constants import env_vars
from constants.security import (
    BLOCK_REQUIRES_IP_OR_USERNAME,
    INVALID_IP,
    INVALID_SCOPE,
    SELF_BLOCK_FORBIDDEN,
    UNKNOWN_CLIENT_IP,
)
from core.account_names import fold_account_name
from core.database import get_db
from core.datetimes import assume_utc
from core.proxy import get_client_ip, normalize_ip
from core.security import should_use_secure_cookies
from models.user import User
from services.security import (
    RETENTION_DAYS,
    create_block,
    list_active_blocks,
    list_recent_attempts,
    purge_old_attempts,
    release_block,
)

logger = logging.getLogger("mediakeeper.api.security")
router = APIRouter(prefix="/api/security", tags=["security"])

VALID_SCOPES = {"admin", "admin_password", "portal", "all"}


class BlockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ip: str | None = Field(default=None, max_length=64)
    username: str | None = Field(default=None, max_length=100)
    scope: str = Field(default="all")
    permanent: bool = True
    blocked_until: CalendarDate | None = None
    reason: str | None = Field(default=None, max_length=200)

    @field_validator("username", mode="before")
    @classmethod
    def _normalize_username(cls, value: object) -> object:
        # Stored in the form the sign-ins are matched with. Runs before max_length:
        # lower() can lengthen a name ("İ" becomes two characters).
        if isinstance(value, str):
            return fold_account_name(value) or None
        return value

    @model_validator(mode="after")
    def _check_target_and_scope(self) -> "BlockRequest":
        if not self.ip and not self.username:
            raise ValueError(BLOCK_REQUIRES_IP_OR_USERNAME)
        if self.scope not in VALID_SCOPES:
            raise ValueError(INVALID_SCOPE)
        return self


@router.get("/attempts")
async def get_attempts(
    limit: int = Query(100, ge=1, le=500),
    scope: str | None = Query(None),
    only_failures: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    if scope and scope not in VALID_SCOPES:
        raise HTTPException(status_code=400, detail=INVALID_SCOPE)
    return {
        "items": await list_recent_attempts(
            db, limit=limit, scope=scope, only_failures=only_failures,
        ),
        # The tab names this span when it offers the purge: one number, one source.
        "retention_days": RETENTION_DAYS,
    }


@router.get("/blocks")
async def get_blocks(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return {"items": await list_active_blocks(db)}


@router.post("/blocks")
async def post_block(
    payload: BlockRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_user),
):
    blocked_until = assume_utc(payload.blocked_until)
    # A non-permanent block with no future expiry is inert (never active and
    # hidden from the list) — reject it so the operator isn't misled into
    # thinking an attacker is blocked mid-incident.
    if not payload.permanent and (
        blocked_until is None or blocked_until <= datetime.now(timezone.utc)
    ):
        raise HTTPException(status_code=400, detail="block_requires_future_expiry")
    # Refuse self-block: a block on the operator's own username or current IP
    # locks them out of the backoffice once their JWT expires (hard to recover
    # on a single-admin instance).
    if payload.username and payload.username == fold_account_name(admin.username):
        raise HTTPException(status_code=400, detail=SELF_BLOCK_FORBIDDEN)
    ip = None
    if payload.ip:
        # Stored in the canonical form sign-ins are matched with. A range or a typo
        # would never match anyone, so only an address or the unknown marker passes.
        ip = normalize_ip(payload.ip)
        if ip is None and payload.ip.strip().lower() == UNKNOWN_CLIENT_IP:
            ip = UNKNOWN_CLIENT_IP
        if ip is None:
            raise HTTPException(status_code=400, detail=INVALID_IP)
    # An operator whose own address cannot be read signs in under the unknown marker.
    if ip and ip == (get_client_ip(request) or UNKNOWN_CLIENT_IP):
        raise HTTPException(status_code=400, detail=SELF_BLOCK_FORBIDDEN)
    block_id = await create_block(
        db,
        admin_id=admin.id,
        ip=ip,
        username=payload.username,
        scope=payload.scope,
        permanent=payload.permanent,
        blocked_until=blocked_until,
        reason=payload.reason,
    )
    return {"id": block_id}


@router.delete("/blocks/{block_id}")
async def remove_block(
    block_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_user),
):
    released = await release_block(db, block_id)
    if released is None:
        raise HTTPException(status_code=404, detail="block_not_found")
    # The rows are gone: this line is the only trace of who lifted what.
    logger.info("[SECURITY] unblock admin_id=%s removed=%r", admin.id, released["removed"])
    return {"success": True, **released}


@router.post("/attempts/purge")
async def purge_attempts(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_user),
):
    """Admin-triggered purge of the attempts older than the retention period;
    nothing schedules it."""
    deleted = await purge_old_attempts(db)
    # The rows are gone: this line is the only trace of who dropped how many.
    logger.info("[SECURITY] attempts purged admin_id=%s deleted=%s", admin.id, deleted)
    return {"deleted": deleted}


@router.get("/transport")
async def get_transport_state(
    request: Request,
    _: User = Depends(get_current_user),
):
    """Report how this very request reached the application, for the Security tab.

    The scheme is the one the middleware settled on, so a trusted proxy that
    terminated TLS reads as ``https`` here. Booleans and the scheme only: the
    proxy allowlist and the values of the variables never leave the server.
    """
    return {
        "scheme": request.url.scheme,
        "secure_cookies": should_use_secure_cookies(request),
        "cookie_secure_set": os.getenv(env_vars.COOKIE_SECURE, "").strip() != "",
        "trusted_proxies_set": os.getenv(env_vars.TRUSTED_PROXIES, "").strip() != "",
    }
