"""What this installation has nothing of, that some trophies take: series, 4K titles, TMDB.

The hundred percent does not ask for those (``achievements_required``), and the trophy it ends on is given for
good. So this is looked at once an hour, after the libraries are read, and in doubt what was said before stands:
a title that passes through, a disk that is off, a library just made change nothing.
"""
import json
import logging
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.achievements import LACKING_KEY, NEEDS_4K, NEEDS_SERIES, NEEDS_TMDB
from models.library_title import LibraryTitle
from models.portal.emby_tmdb_index import EmbyTmdbIndex
from services.portal.achievements_required import load_lacking
from services.portal.trophy_rules import EPISODE, SETTLING, are_known, load_libraries
from services.settings import set_setting
from services.tmdb import _get_tmdb_key

logger = logging.getLogger("mediakeeper.portal.achievements")


async def note_what_is_lacking(db: AsyncSession) -> None:
    said = await load_lacking(db)
    answers = {**await _lacking_titles(db, datetime.now(UTC)), NEEDS_TMDB: await _lacks_tmdb(db)}
    lacking = {kind for kind, answer in answers.items() if (kind in said if answer is None else answer)}
    if lacking != said:
        await set_setting(db, LACKING_KEY, json.dumps(sorted(lacking)))
        logger.info("[ACHIEVEMENTS] The hundred percent leaves out what needs: %s", ", ".join(sorted(lacking)) or "nothing")


async def _lacking_titles(db: AsyncSession, now: datetime) -> dict[str, bool | None]:
    """``None`` when it cannot be told. A title is there once it stayed two weeks, and until the readings of
    a week have missed it."""
    libraries = await load_libraries(db)

    async def lacks(some: ColumnElement[bool], maybe: ColumnElement[bool], known: bool) -> bool | None:
        if await db.scalar(select(exists().where(some, LibraryTitle.arrived_at <= now - SETTLING))):
            return False
        return True if known and not await db.scalar(select(exists().where(maybe))) else None

    episodes = LibraryTitle.item_type == EPISODE
    return {
        NEEDS_SERIES: await lacks(episodes, episodes, bool(libraries) and are_known(libraries)),
        # Empty, a title may be in 4K.
        NEEDS_4K: await lacks(
            LibraryTitle.is_4k.is_(True), LibraryTitle.is_4k.is_not(False),
            bool(libraries) and all(library.is_settled for library in libraries),
        ),
    }


async def _lacks_tmdb(db: AsyncSession) -> bool:
    """Neither a key nor anything it ever told: a key taken away for a while changes nothing."""
    return not await _get_tmdb_key(db) and not await db.scalar(select(exists().where(EmbyTmdbIndex.enriched_at.is_not(None))))
