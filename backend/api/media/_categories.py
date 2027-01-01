"""Endpoints for dynamic media category management."""
import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import get_current_user
from core.database import get_db
from models.user import User
from services.media_manager import get_categories, save_categories
from services.media_manager.categories import (
    _make_unique_category_key,
    _slugify_category_key,
)
from services.title_evidence import plain

from ._helpers import _confine_browse_path

logger = logging.getLogger("mediakeeper.api.media")
router = APIRouter()


class CategoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    path: str


class CategoryOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keys: list[str]


@router.get("/categories")
async def list_categories(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Return the list of media categories."""
    return await get_categories(db)


@router.post("/categories")
async def add_category(
    req: CategoryRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Add a new media category."""
    label = req.label.strip()
    path = req.path.strip()
    if not label or not path:
        return {"error": "name_and_path_required"}
    # Confine the user path to an allowed media root (realpath + prefix check);
    # nothing here reads the filesystem with the raw path (path-injection safe).
    confined = _confine_browse_path(path)
    if confined is None:
        return {"error": "path_outside_allowed_zones"}
    cats = await get_categories(db)
    if any(c["label"] == label or plain(label) and plain(c["label"]) == plain(label) for c in cats):
        return {"error": f"category_already_exists: {label}"}
    # A name in another alphabet leaves nothing for a key, and two names can leave the same.
    key = _make_unique_category_key(_slugify_category_key(label), {c["key"] for c in cats})
    cats.append({"key": key, "label": label, "path": confined})
    await save_categories(db, cats)
    logger.info("Category added: %s → %s by %s", label, confined, _.username)
    return {"ok": True, "categories": cats}


@router.delete("/categories/{cat_key}")
async def remove_category(
    cat_key: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Delete a media category."""
    cats = await get_categories(db)
    new_cats = [c for c in cats if c["key"] != cat_key]
    if len(new_cats) == len(cats):
        return {"error": "category_not_found"}
    await save_categories(db, new_cats)
    logger.info("Category deleted: %s by %s", cat_key, _.username)
    return {"ok": True, "categories": new_cats}


@router.put("/categories/order")
async def reorder_categories(
    req: CategoryOrderRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Persist a new tab order. The body must be a pure permutation of the
    existing category keys — this endpoint never adds or removes a category."""
    cats = await get_categories(db)
    by_key = {c["key"]: c for c in cats}
    if len(req.keys) != len(cats) or set(req.keys) != set(by_key):
        return {"error": "category_set_mismatch"}
    reordered = [by_key[k] for k in req.keys]
    await save_categories(db, reordered)
    logger.info("Categories reordered by %s", _.username)
    return {"ok": True, "categories": reordered}
