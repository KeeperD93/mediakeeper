"""What the bell already told a member of a series, through a request of theirs."""
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_REQUEST_SEASON_AVAILABLE,
)
from constants.tmdb_media import TMDB_MEDIA_TV
from models.portal.event import MKNotification
from models.portal.request import MediaRequest
from services.portal.requests_fulfill import requested_episodes


@dataclass(frozen=True)
class Heard:
    """The part of a series a request said is there: the episodes by season, none given for a whole
    season, and no season for the whole series."""

    seasons: dict[int, set[int] | None] | None

    def covers(self, season: int, episode: int) -> bool:
        if self.seasons is None:
            return True
        episodes = self.seasons.get(season, set())
        return episodes is None or episode in episodes


async def heard_from_requests(
    db: AsyncSession, user_ids: Collection[int], tmdb_id: int, since: datetime,
) -> dict[int, list[Heard]]:
    """By member. Read from the bell: one who turned these situations off heard nothing."""
    lines = [
        line for line in await db.execute(
            select(MKNotification.user_id, MKNotification.type, MKNotification.payload).where(
                MKNotification.user_id.in_(user_ids), MKNotification.created_at >= since,
                MKNotification.type.in_((NOTIF_REQUEST_AVAILABLE, NOTIF_REQUEST_SEASON_AVAILABLE)),
            )
        )
        if (line.payload.get("tmdb_id"), line.payload.get("media_type")) == (tmdb_id, TMDB_MEDIA_TV)
    ]
    heard: dict[int, list[Heard]] = defaultdict(list)
    if not lines:
        return heard
    requests = await db.execute(
        select(MediaRequest.id, MediaRequest.requested_seasons)
        .where(MediaRequest.id.in_({line.payload.get("request_id") for line in lines}))
    )
    asked = {request.id: request.requested_seasons for request in requests}
    for user_id, kind, payload in lines:
        whole = kind == NOTIF_REQUEST_AVAILABLE
        heard[user_id].append(Heard(
            requested_episodes(asked.get(payload.get("request_id"))) if whole else {payload.get("season"): None}
        ))
    return heard
