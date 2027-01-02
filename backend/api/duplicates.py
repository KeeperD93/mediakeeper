from itertools import zip_longest
from pathlib import PurePath
from typing import Annotated, List, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete, func

from constants.duplicate_errors import KEPT_ELSEWHERE, RULES_CHANGED, TRASH_OFF
from constants.duplicate_trash import DELETED, TRASHED
from core.database import get_db, insert_into, release_connection
from core.rate_limit import PER_ITEM_LIMIT, admin_user_or_ip_key, limiter
from services.duplicate_rules import get_rules, save_rules
from services.duplicate_trash import Done, get_trash_settings, remember
from services.duplicates import Told, delete_copy, list_duplicates
from api.auth import admin_at_the_files, get_current_user
from models.user import User
from models.ignored_duplicate import IgnoredDoublon
from models.duplicate_cleanup import DoublonCleanup

router = APIRouter(prefix="/api/duplicates", tags=["duplicates"])


@router.get("")
async def fetch_duplicates(
    force: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return await list_duplicates(db, force) or []


class ShownCopy(BaseModel):
    """A copy as the screen showed it, 0 for what the media server does not say."""
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=4096)
    size_bytes: int = Field(default=0, ge=0)
    duration_s: int = Field(default=0, ge=0)
    # Required: a page opened before languages were shown could not have warned of any.
    audio: list[Annotated[str, Field(max_length=64)]] = Field(min_length=1, max_length=200)


class CopyToDelete(ShownCopy):
    # As the page names it: what the trash and the history say of a file.
    title: str = Field(max_length=4096)
    # The versions the user was told would stay: one of them must be on the disk.
    kept: list[ShownCopy] = Field(min_length=1, max_length=1000)
    # Set once the user was told that the version kept is another programme.
    despite_difference: bool = False
    # The languages the user was told go with this copy.
    despite_languages: list[Annotated[str, Field(max_length=64)]] = Field(default=[], max_length=200)
    # Sent by the rules: a version that stays for its language alone does not stand for the one they chose.
    every_kept: bool = False


class DeleteCopiesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # What the user was told: gone for good, or kept in the trash. Required, a page that says nothing of it promised neither.
    for_good: bool
    copies: list[CopyToDelete] = Field(min_length=1, max_length=100)


@router.post("/delete")
@limiter.limit(PER_ITEM_LIMIT, key_func=admin_user_or_ip_key)
async def delete_copies(
    req: DeleteCopiesRequest, request: Request, db: AsyncSession = Depends(get_db), _: User = Depends(admin_at_the_files),
):
    """Delete copies one by one, or put them in the trash, each only if another version of the title remains.

    One result per copy, in the order received: ``success`` or an ``error`` code."""
    if not req.for_good and not (await get_trash_settings(db)).on:
        return {"results": [{"error": TRASH_OFF}] * len(req.copies)}
    await release_connection(db)
    kept_paths = {other.path for copy in req.copies for other in copy.kept}
    results = []
    for copy in req.copies:
        if copy.path in kept_paths:
            results.append({"error": KEPT_ELSEWHERE})
            continue
        kept = [other.model_dump() for other in copy.kept]
        told = Told(copy.despite_difference, copy.despite_languages, copy.every_kept, req.for_good)
        result = await delete_copy(copy.model_dump(), kept, told)
        if "error" not in result:
            await remember(db, DELETED if req.for_good else TRASHED, Done(copy.title, PurePath(copy.path).name, result.pop("size")))
        results.append(result)
    return {"results": results}


@router.get("/count")
async def count_duplicates(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Return the number of non-ignored duplicates, ``None`` when the media server says nothing."""
    all_duplicates = await list_duplicates(db)
    if all_duplicates is None:
        return {"count": None, "total": None, "ignored": None}
    # Fetch the ignored keys
    ignored_res = await db.execute(select(IgnoredDoublon.doublon_key))
    ignored_keys = {r[0] for r in ignored_res.all()}
    # Generate the key for each duplicate and filter
    # Frontend format: {id}_{number of copies the media server names}
    active = 0
    for d in all_duplicates:
        key = f"{d['id']}_{d['copies']}"
        if key not in ignored_keys:
            active += 1
    return {"count": active, "total": len(all_duplicates), "ignored": len(ignored_keys)}


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: Literal["resolution", "codec", "keep_largest", "keep_smallest"]
    value: str = Field(default="", max_length=32)


class RulesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rules: list[Rule] = Field(max_length=50)
    # The rules the page showed before the change, null when nobody had saved any.
    replaces: list[Rule] | None = Field(max_length=50)


@router.get("/rules")
async def read_rules(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    return {"rules": await get_rules(db)}


@router.put("/rules")
async def write_rules(req: RulesRequest, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    sent = req.model_dump()
    if not await save_rules(db, **sent):
        raise HTTPException(status_code=409, detail=RULES_CHANGED)
    return {"rules": sent["rules"]}


# ── Ignored ──

class IgnoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keys: List[Annotated[str, Field(max_length=512)]] = Field(max_length=1000)
    titles: List[Annotated[str, Field(max_length=512)]] = Field(default=[], max_length=1000)

@router.get("/ignored")
async def list_ignored(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    result = await db.execute(select(IgnoredDoublon).order_by(IgnoredDoublon.ignored_at.desc()))
    return [{"key": r.doublon_key, "title": r.title, "ignored_at": r.ignored_at.isoformat() if r.ignored_at else None} for r in result.scalars().all()]

@router.post("/ignored/add")
async def add_ignored(req: IgnoreRequest, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    titles = dict(zip_longest(req.keys, req.titles[:len(req.keys)]))
    added = []
    if titles:
        # In one order for all: the same keys ignored twice at once would otherwise each wait for the other.
        rows = [{"doublon_key": key, "title": titles[key]} for key in sorted(titles)]
        added = (await db.scalars(
            insert_into(db, IgnoredDoublon).values(rows).on_conflict_do_nothing().returning(IgnoredDoublon.id)
        )).all()
        await db.commit()
    return {"success": True, "added": len(added)}

@router.post("/ignored/remove")
async def remove_ignored(req: IgnoreRequest, db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    for key in req.keys:
        await db.execute(delete(IgnoredDoublon).where(IgnoredDoublon.doublon_key == key))
    await db.commit()
    return {"success": True}


# ── Cleanup history ──

@router.get("/history")
async def get_history(
    limit: int = Query(50, ge=1, le=200),
    cursor: str = Query(""),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    from core.pagination import decode_cursor, build_cursor_response

    query = select(DoublonCleanup).order_by(DoublonCleanup.id.desc())

    # Count total
    total_res = await db.execute(select(func.count(DoublonCleanup.id)))
    total = total_res.scalar() or 0

    # Cursor
    decoded = decode_cursor(cursor)
    if decoded and "id" in decoded:
        query = query.where(DoublonCleanup.id < decoded["id"])

    result = await db.execute(query.limit(limit + 1))
    rows = result.scalars().all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [
        {"id": r.id, "title": r.title, "filename": r.filename, "size_bytes": r.size_bytes, "action": r.action, "created_at": r.created_at.isoformat() if r.created_at else None}
        for r in rows
    ]
    return build_cursor_response(items, total, limit, cursor_field="id", has_more=has_more)

@router.get("/history/stats")
async def get_history_stats(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_user)):
    total_res = await db.execute(select(func.count(DoublonCleanup.id)).where(DoublonCleanup.action == DELETED))
    size_res = await db.execute(select(func.coalesce(func.sum(DoublonCleanup.size_bytes), 0)).where(DoublonCleanup.action == DELETED))
    return {
        "total_deleted": total_res.scalar() or 0,
        "total_bytes_freed": size_res.scalar() or 0,
    }
