"""One title put in the index, as a scan does."""
from sqlalchemy.ext.asyncio import AsyncSession

from services.portal.emby_index._index_ops import FoundTitle, record_titles


async def upsert(db: AsyncSession, *found, **more) -> None:
    assert await record_titles(db, [FoundTitle(*found, **more)]) == 0
