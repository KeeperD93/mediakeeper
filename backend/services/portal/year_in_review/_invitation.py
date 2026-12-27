"""The card of the profile page that invites a member to look back on their year, until they have."""
import json
from collections.abc import Sequence
from datetime import datetime, tzinfo
from typing import Final

from sqlalchemy import ColumnElement
from sqlalchemy.ext.asyncio import AsyncSession

from services.instance_time import get_instance_zone
from services.settings import load_preferences, upsert_user_preferences

from ._years import LOOKING_BACK_MONTH, started_in, years_watched

# The month the year under way has little left to add.
_LAST_MONTH: Final[int] = 12
# Holds the month they looked back in: seen in December, the year is whole in January and invites again.
_LOOKED_BACK_KEY: Final[str] = "portal_year_in_review_looked_back"


def _year_to_tell(now: datetime) -> int | None:
    """The one about to end, then the one just ended. The rest of the year, nobody is invited."""
    if now.month == LOOKING_BACK_MONTH:
        return now.year - 1
    return now.year if now.month == _LAST_MONTH else None


def _month(now: datetime) -> str:
    return f"{now:%Y-%m}"


async def year_to_invite_to(
    db: AsyncSession, user_id: int, played: Sequence[ColumnElement[bool]], zone: tzinfo,
) -> int | None:
    """The year the card opens. ``None`` out of season, once looked at, or when ``played`` keeps nothing of it."""
    now = datetime.now(zone)
    year = _year_to_tell(now)
    if year is None or (await load_preferences(db, user_id)).get(_LOOKED_BACK_KEY) == _month(now):
        return None
    return year if await years_watched(db, (*played, *started_in(year, zone)), now, zone) else None


async def looked_back(db: AsyncSession, user_id: int, year: int) -> None:
    """They saw ``year`` to its end. Another one than that of the card leaves the card where it is."""
    now = datetime.now(await get_instance_zone(db))
    if year != _year_to_tell(now):
        return
    # Locked: the daily digest and the changelog write to the same JSON.
    kept = await load_preferences(db, user_id, lock_row=True)
    await upsert_user_preferences(db, user_id, preferences=json.dumps(kept | {_LOOKED_BACK_KEY: _month(now)}))
