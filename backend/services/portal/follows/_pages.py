"""A page of what a member keeps: the titles they can see, in the language they read."""
from operator import itemgetter
from typing import Final

from sqlalchemy.ext.asyncio import AsyncSession

from constants.follows import TITLES_PER_PAGE
from core.database import release_connection
from core.pagination import decode_cursor, encode_cursor
from services.portal.adult_filter import drop_adult
from services.portal.adult_marks_cache import confirmed_marks
from services.portal.media_title_localize import localize_titles
from services.tmdb import _get_tmdb_key

# For the whole page: a title TMDB is slow to give is shown under the name it was kept with.
_NAMES_WAIT_SECONDS: Final[float] = 3.0
# What a title says of itself for the page to be made, and the member is not told.
_NOT_SHOWN: Final[frozenset[str]] = frozenset({"adult", "place"})


async def page_of(db: AsyncSession, kept: list[dict], cursor: str | None, *, locale: str, hide_adult: bool) -> dict:
    """The titles that come after ``cursor``, without the adult ones for whoever hides them since.

    ``place`` says where each goes in the list, and the cursor repeats that of the last one shown: a
    title let go of between two pages hides no other.
    """
    visible = drop_adult(kept, hide_adult, marked=await confirmed_marks(db), hide_genreless=False)
    left = _after(cursor, sorted(visible, key=itemgetter("place")))
    page = left[:TITLES_PER_PAGE]
    following = encode_cursor({"place": page[-1]["place"]}) if len(left) > len(page) else None
    # Asked first, and in memory from then on: nothing takes the connection back while TMDB answers.
    await _get_tmdb_key(db)
    await release_connection(db)
    named = await localize_titles(db, page, locale, within=_NAMES_WAIT_SECONDS)
    return {
        "items": [{key: value for key, value in title.items() if key not in _NOT_SHOWN} for title in named],
        "next_cursor": following,
    }


def _after(cursor: str | None, titles: list[dict]) -> list[dict]:
    place = (decode_cursor(cursor or "") or {}).get("place")
    if place is None:
        return titles
    try:
        return [title for title in titles if title["place"] > place]
    except TypeError:  # No cursor of ours: the list starts over, as the others do.
        return titles
