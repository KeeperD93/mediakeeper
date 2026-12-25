"""What an administrator still has to give the portal: told to them, and why a page is empty."""
from sqlalchemy.ext.asyncio import AsyncSession

from constants.portal_setup import SETUP_COUNTRY, SETUP_TMDB_KEY
from services.instance_country import get_instance_country, is_country_guessed
from services.tmdb import _get_tmdb_key


async def missing_setup(db: AsyncSession, *, is_admin: bool) -> list[str]:
    """A member is only told of what empties the pages."""
    missing = [] if await _get_tmdb_key(db) else [SETUP_TMDB_KEY]
    if is_admin and (not await get_instance_country(db) or await is_country_guessed(db)):
        missing.append(SETUP_COUNTRY)
    return missing
