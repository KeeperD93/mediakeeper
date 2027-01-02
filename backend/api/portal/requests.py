"""Portal media request endpoints."""
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from api.portal._member_picks import RequestedSeasons
from api.portal.deps import get_request_lang, require_admin, require_permission
from core.database import get_db
from core.i18n import get_request_locale
from core.rate_limit import limiter, portal_user_or_ip_key
from models.portal.profile import UserProfile
from models.user import User
from services.portal import requests as req_svc
from services.portal.achievements import (
    BESIDE_WATCHING,
    safe_check_all_achievements_in_new_session,
)
from services.portal.admin import get_portal_flag
from services.portal.admin_users_constants import ROLE_ADMIN
from services.portal.image_urls import safe_image_url

router = APIRouter(prefix="/requests", tags=["portal-requests"])


class CreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tmdb_id: int
    media_type: str = Field(..., pattern="^(movie|tv)$")
    title: str = Field(..., min_length=1, max_length=500)
    year: int | None = None
    poster_url: str | None = Field(None, max_length=500)
    backdrop_url: str | None = Field(None, max_length=500)
    requested_seasons: RequestedSeasons | None = None
    on_behalf_of: int | None = None

    # Stored, then re-served to the community list and the admin queue
    # (background-image / <img src> sinks): same rule as featured titles
    # and lists.
    @field_validator("poster_url", "backdrop_url")
    @classmethod
    def _safe_image_url(cls, v: str | None) -> str | None:
        return safe_image_url(v)


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(..., pattern="^(approved|rejected|available)$")
    reason: str | None = Field(None, max_length=500)
    # Mark available even though Emby does not hold the content (admin confirmed).
    force: bool = False
    # What the page showed: decided otherwise since, the administrator is told.
    expected: str | None = Field(None, pattern="^(pending|approved|rejected|available)$")


@router.get("")
async def list_requests(
    status_filter: str | None = Query(None, alias="status"),
    cursor: str | None = None,
    limit: int = Query(25, ge=1, le=100),
    locale: str = Depends(get_request_locale),
    up: tuple[User, UserProfile] = Depends(require_permission("can_portal")),
    db: AsyncSession = Depends(get_db),
):
    return await req_svc.list_requests(
        db,
        status_filter,
        cursor,
        limit,
        include_sensitive=False,
        locale=locale,
    )


@router.get("/admin")
async def list_requests_admin(
    status_filter: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
    sort: str = Query("recent", pattern="^(recent|oldest|title)$"),
    media_type: str | None = Query(None, alias="type", pattern="^(movie|tv)$"),
    hide_available: bool = False,
    locale: str = Depends(get_request_locale),
    _: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    # Admin queue: offset pagination + server-side sort/filter so the
    # toolbar acts on the whole set, not just the loaded page.
    return await req_svc.list_requests(
        db,
        status_filter,
        limit=per_page,
        page=page,
        sort=sort,
        media_type=media_type,
        hide_available=hide_available,
        include_sensitive=True,
        locale=locale,
    )


BATCH_STATUS_MAX_IDS = 100
# Outer raw-payload guard: a multiplier of the unique cap leaves room
# for legitimate clients that submit duplicates without letting an
# absurd payload reach the dedup loop.
BATCH_STATUS_MAX_RAW_IDS = BATCH_STATUS_MAX_IDS * 10


class TitleAsked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    media_type: Literal["movie", "tv"]
    tmdb_id: int


class BatchStatusQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[TitleAsked] = Field(..., max_length=BATCH_STATUS_MAX_RAW_IDS)


@router.post("/batch-status")
# 3600/minute (was the global 120 default) — infinite-scroll discover fires
# one batch lookup per loaded page, so a fast browse bursts past 120. The high
# ceiling clears that while still bounding abuse (per-account scope).
@limiter.limit("3600/minute", key_func=portal_user_or_ip_key)
async def batch_status(
    data: BatchStatusQuery,
    request: Request,
    lang: str = Depends(get_request_lang),
    up: tuple[User, UserProfile] = Depends(require_permission("can_portal")),
    db: AsyncSession = Depends(get_db),
):
    """
    Return the **global** request status for a list of {media_type, tmdb_id}.

    Used by the portal to mark cards as already requested ("post-it"
    badge + greyed-out request button) regardless of which user filed
    the request — the rule is global, no double-requesting.

    The cap is applied **after** dedup so a client that legitimately
    repeats titles in the same payload still works as long as
    the deduplicated count stays under ``BATCH_STATUS_MAX_IDS``.

    ``requested_by`` is the requester's public name (pseudo, generated
    pseudo or admin label, in the viewer's language), never their sign-in
    name: the admin request queue keeps that one to moderate.

    When the admin has enabled ``anonymize_requests`` in the Portal
    settings, the ``requested_by`` field is stripped from the response
    for non-admin users so nobody can tell who filed a given request.
    Admins keep it so they can moderate. It is empty for a private profile and
    for a closed or deleted account, admins aside.

    Response: { "media_type:tmdb_id": { "status": "pending"|"approved"|"rejected"|"available",
                               "requested_at": "...", "requested_by"?: "pseudo" } }
    Titles nobody requested are simply omitted from the result.
    """
    if not data.items:
        return {"results": {}}

    titles = list(dict.fromkeys((item.media_type, item.tmdb_id) for item in data.items))
    if len(titles) > BATCH_STATUS_MAX_IDS:
        raise HTTPException(status_code=422, detail="too_many_tmdb_ids")

    user, profile = up
    is_admin = profile.role == ROLE_ADMIN
    anonymize = False
    if not is_admin:
        anonymize = await get_portal_flag(db, "portal.anonymize_requests")

    return {"results": await req_svc.get_batch_status(
        db, titles, anonymize=anonymize, name_everyone=is_admin, viewer_id=user.id, lang=lang,
    )}


@router.post("")
async def create_request(
    data: CreateRequest,
    background_tasks: BackgroundTasks,
    up: tuple[User, UserProfile] = Depends(require_permission("can_portal")),
    db: AsyncSession = Depends(get_db),
):
    user, profile = up
    req_data = data.model_dump()

    # Admin creating on behalf of a user
    if data.on_behalf_of and profile.role == ROLE_ADMIN:
        target_user_id = data.on_behalf_of
        req_data["requested_by_admin"] = user.id
    else:
        target_user_id = user.id

    is_admin = profile.role == ROLE_ADMIN
    result = await req_svc.create_request(db, target_user_id, req_data, is_admin=is_admin)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])

    # Grant XP for creating a request (capped at 5/day by the XP service)
    try:
        from services.portal.xp import grant_xp
        req_id = result.get("id") or result.get("request_id") or "unknown"
        await grant_xp(db, target_user_id, "request_created", str(req_id))
    except Exception:  # noqa: S110 -- intentional best-effort fallback, silently degrades to default behaviour
        pass  # XP is best-effort, never blocks the request

    background_tasks.add_task(
        safe_check_all_achievements_in_new_session,
        target_user_id,
        "request_created",
        only=BESIDE_WATCHING,
    )
    return result


@router.put("/{request_id}/status")
async def update_status(
    request_id: int,
    data: StatusUpdate,
    background_tasks: BackgroundTasks,
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user, _ = admin
    result = await req_svc.update_request_status(
        db, request_id, data.status, user.id, data.reason, force=data.force, expected=data.expected,
    )
    if "error" in result:
        # 409: the content is not (verifiably) in Emby, the admin may force it; or somebody else decided first.
        status_code = 404 if result["error"] == "not_found" else 409
        raise HTTPException(status_code=status_code, detail=result["error"])

    # Status flips can unlock community trophies for the original requester
    # (e.g. ambassador on `approved`). Run in the background — the admin
    # response should not wait on it. Skip if the requester was GDPR-purged.
    requester_id = result.get("user_id")
    if requester_id is not None:
        background_tasks.add_task(
            safe_check_all_achievements_in_new_session,
            requester_id,
            "request_status_change",
            only=BESIDE_WATCHING,
        )
    return result


@router.delete("/{request_id}")
async def delete_request_endpoint(
    request_id: int,
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Admin: hard-delete a request (row removed entirely, not just rejected)."""
    result = await req_svc.delete_request(db, request_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.get("/quota")
async def get_quota(
    up: tuple[User, UserProfile] = Depends(require_permission("can_portal")),
    db: AsyncSession = Depends(get_db),
):
    user, profile = up
    result = await req_svc.get_user_quota(db, user.id)
    if profile.role == ROLE_ADMIN:
        result["unlimited"] = True
    return result


@router.get("/admin/blacklist")
async def list_blacklist_endpoint(
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """List media auto-blocked after reaching 3 rejections. Admin-only."""
    from services.portal.requests_blacklist import list_blacklist
    return {"items": await list_blacklist(db)}


@router.delete("/admin/blacklist/{blacklist_id}")
async def unblock_blacklist_endpoint(
    blacklist_id: int,
    admin: tuple[User, UserProfile] = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Unblock a blacklisted media so users can request it again."""
    from services.portal.requests_blacklist import unblock_media
    result = await unblock_media(db, blacklist_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result
