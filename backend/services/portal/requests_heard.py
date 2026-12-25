"""What the bell tells a member through a request of theirs, for nothing else to say it again."""
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.notifications import (
    NOTIF_REQUEST_AVAILABLE,
    NOTIF_REQUEST_SEASON_AVAILABLE,
)
from constants.requests import OPEN_REQUEST_STATUSES
from constants.tmdb_media import TMDB_MEDIA_TV
from core.datetimes import assume_utc
from models.portal.event import MKNotification
from models.portal.request import MediaRequest
from services.portal.notification_prefs import readers_of
from services.portal.requests_fulfill import requested_episodes

_REQUEST_LINES: Final[tuple[str, ...]] = (NOTIF_REQUEST_AVAILABLE, NOTIF_REQUEST_SEASON_AVAILABLE)
# The request of a title that lands is told within minutes. An older line was about another arrival.
_JUST_TOLD: Final[timedelta] = timedelta(days=1)


async def told_by_their_request(db: AsyncSession, titles: Collection[tuple[int, str]]) -> dict[int, set[tuple[int, str]]]:
    """Per member, those of ``titles``, by TMDB id and media type, that a request of theirs speaks of: it
    just said they are there, or is still open and will."""
    heard: dict[int, set[tuple[int, str]]] = defaultdict(set)
    if not titles:
        return heard
    waiting = (await db.execute(
        select(MediaRequest.user_id, MediaRequest.tmdb_id, MediaRequest.media_type).where(
            MediaRequest.tmdb_id.in_({tmdb_id for tmdb_id, _ in titles}), MediaRequest.status.in_(OPEN_REQUEST_STATUSES),
        )
    )).all()
    readers = set(await readers_of(db, [request.user_id for request in waiting], NOTIF_REQUEST_AVAILABLE))
    said = (await db.execute(
        select(MKNotification.user_id, MKNotification.payload).where(
            MKNotification.type.in_(_REQUEST_LINES), MKNotification.created_at >= datetime.now(UTC) - _JUST_TOLD,
        )
    )).all()
    for user_id, title in (
        *((request.user_id, (request.tmdb_id, request.media_type)) for request in waiting if request.user_id in readers),
        *((line.user_id, (line.payload.get("tmdb_id"), line.payload.get("media_type"))) for line in said),
    ):
        if title in titles:
            heard[user_id].add(title)
    return heard


@dataclass(frozen=True)
class Heard:
    """The part of a series a request said is there, and when: the episodes by season, none given for
    a whole season, and no season for the whole series."""

    at: datetime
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
            select(
                MKNotification.user_id, MKNotification.type, MKNotification.payload, MKNotification.created_at,
            ).where(
                MKNotification.user_id.in_(user_ids), MKNotification.created_at >= since,
                MKNotification.type.in_(_REQUEST_LINES),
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
    for user_id, kind, payload, created_at in lines:
        whole = kind == NOTIF_REQUEST_AVAILABLE
        heard[user_id].append(Heard(
            cast(datetime, assume_utc(created_at)),
            requested_episodes(asked.get(payload.get("request_id"))) if whole else {payload.get("season"): None},
        ))
    return heard
