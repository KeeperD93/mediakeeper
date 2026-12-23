"""Maintenance: remove library from cache, resolve series image, migrate library_name and episode genres."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import get_current_user
from core.database import get_db
from models.playback_stats import LibraryCache
from models.user import User

router = APIRouter()


@router.delete("/libraries/{lib_id}")
async def delete_library_cache(
    lib_id: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Take a library off the page until it is read again. Only hidden: the media server can still
    hold it, and whoever wants a title of every library, or all of one, must go on being told of it."""
    result = await db.execute(update(LibraryCache).where(LibraryCache.lib_id == lib_id).values(updated_at=None))
    await db.commit()
    return {"deleted": result.rowcount > 0, "lib_id": lib_id}


@router.get("/series/image/{series_name:path}")
async def series_image_id(
    series_name: str,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Resolve a series name to its Emby ID for the image."""
    from services.emby import search_series_id
    sid = await search_series_id(db, series_name)
    return {"series_id": sid}


@router.post("/migrate/library-names")
async def migrate_library_names(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Re-resolve library names that are missing or not a real Emby library
    (a sub-folder / slug such as ``Archives``) via the Emby Ancestors API.

    Thin wrapper over the shared repair routine — the same repair also runs
    automatically with the periodic library-cache refresh. Requests the per-row
    ``details`` so the admin overlay can show migrated rows and the raw Emby
    ancestry of unresolved ones."""
    from services.stats_aggregator.libraries import repair_library_names

    return await repair_library_names(db, collect_details=True)


@router.post("/migrate/episode-genres")
async def migrate_episode_genres(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Stamp the genres of its series on every episode row stored without any.

    Emby leaves the genres empty on an episode, so every episode recorded before
    the collector learnt to read the series was stored without one. Thin wrapper
    over the shared repair routine — the same repair also runs with the periodic
    library-cache pass. Requests the per-series ``details`` so the admin can see
    which series were filled in."""
    from services.stats_aggregator import repair_episode_genres

    return await repair_episode_genres(db, collect_details=True)


class RecreatedItemsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: False only reports what would move; True rewrites the history rows.
    apply: bool = False


@router.post("/migrate/recreated-items")
async def migrate_recreated_items(
    data: RecreatedItemsRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Pair the history of titles the media server recreated with their new ids.

    A folder rename makes the server drop a title and add it again under a new
    internal id, leaving the rows recorded before the rename out of reach: the
    charts then split that title in two. Thin wrapper over the shared repair
    routine. Reports by default — the card shows what would move and the admin
    decides — and requests the per-row ``details`` so the pairing can be read
    before it is applied."""
    from services.stats_aggregator.recreated import repair_recreated_items

    return await repair_recreated_items(db, apply=data.apply, collect_details=True, admin_user_id=user.id)
