"""Discovery endpoints: quota, scan, suggest-path, series matrix, streams."""
import asyncio

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from api.auth import get_current_user
from core.database import AsyncSessionLocal, get_db, release_connection
from models.user import User
from services.opensubtitles import (
    get_available_counts,
    get_quota,
    get_series_matrix,
    remove_streams,
    scan_missing_subtitles,
    suggest_subtitle_path,
)

from ._schemas import (
    AvailableCountRequest,
    BatchRemoveStreamsRequest,
    RemoveStreamsOperation,
    ScanRequest,
)

router = APIRouter()


@router.get("/quota")
async def quota(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return await get_quota(db)


@router.post("/scan-missing")
async def scan_missing(
    req: ScanRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    results = await scan_missing_subtitles(db, languages=req.languages, library=req.library)
    return {"items": results, "total": len(results)}


@router.get("/suggest-path")
async def suggest_path(
    file_path: str = Query(...),
    language: str = Query("fr"),
    _: User = Depends(get_current_user),
):
    return {"path": suggest_subtitle_path(file_path, language)}


@router.get("/series-matrix/{series_id}")
async def series_matrix(
    series_id: str,
    languages: str = Query(""),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    lang_list = [lang.strip() for lang in languages.split(",") if lang.strip()] if languages else None
    return await get_series_matrix(db, series_id, lang_list)


@router.post("/available-count")
async def available_count(
    req: AvailableCountRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return await get_available_counts(db, [it.model_dump() for it in req.items])


@router.get("/search-streams")
async def search_streams(
    query: str = Query(..., min_length=1),
    stream_type: str = Query("all"),  # all, audio, subtitle
    start: int = Query(0, ge=0),
    limit: int = Query(50, ge=0, le=200),  # 0: only how many there are
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Search the library for files whose streams
    match the query by title or language (e.g. VFQ, commentary, forced)."""
    from services.opensubtitles import search_streams_in_library
    return await search_streams_in_library(db, query=query, stream_type=stream_type, start=start, limit=limit)


# ffmpeg remux is disk- and CPU-heavy; cap how many run at once so a large
# batch can't saturate the NAS.
_MAX_CONCURRENT_REMUX = 2


@router.post("/batch-remove-streams")
async def batch_remove_streams(
    req: BatchRemoveStreamsRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Delete embedded tracks (audio/subtitle) of several files, one remux per file.

    The files run concurrently, bounded by ``_MAX_CONCURRENT_REMUX``, each with
    its own DB session since an ``AsyncSession`` can't be shared across
    concurrent coroutines. One result per operation, in the order received.
    """
    # The one the sign-in was checked with: each file opens its own.
    await release_connection(db)
    sem = asyncio.Semaphore(_MAX_CONCURRENT_REMUX)

    async def _process(op: RemoveStreamsOperation) -> dict:
        streams = [stream.model_dump() for stream in op.streams]
        async with sem, AsyncSessionLocal() as item_db:
            result = await remove_streams(
                item_db, op.item_id, streams, op.file_size, accept_region_loss=req.accept_region_loss,
            )
        return {"item_id": op.item_id, **result}

    return {"results": await asyncio.gather(*(_process(op) for op in req.operations))}
