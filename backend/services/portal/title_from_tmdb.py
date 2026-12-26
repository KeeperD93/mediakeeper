"""The name, year and poster of a title somebody else will read, as TMDB gives them."""
from sqlalchemy.ext.asyncio import AsyncSession

from core.database import release_connection
from services.portal.image_urls import safe_image_url
from services.tmdb import get_media_detail


async def title_from_tmdb(db: AsyncSession, tmdb_id: int, media_type: str) -> dict | None:
    """Asked of TMDB, never of the browser, or a member could dress up any title as another.
    ``None`` when TMDB does not know it, or does not answer. Nothing may be locked yet."""
    await release_connection(db)
    detail = await get_media_detail(media_type, tmdb_id, db)
    title = (detail.get("title") or "").strip()
    if not title:
        return None
    year = detail.get("year") or ""
    return {
        "title": title[:500],
        "year": int(year) if year.isdigit() else None,
        "poster_url": safe_image_url(detail.get("poster")),
    }
