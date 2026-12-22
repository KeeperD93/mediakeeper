"""Who watched a title, and how far: what an administrator reads on its page.

Same figures as Statistics: a launch is one play of the history, the time is the measured
one, never the clock. Watched means finished, as ``PlaybackCompletion`` records it: a title
ticked by hand in the media server was not played.
"""
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import ColumnElement, Float, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.tmdb_media import TMDB_MEDIA_TV
from core.datetimes import to_utc
from models.playback_stats import PlaybackCompletion, PlaybackSession
from models.portal.profile import UserProfile
from models.user import User
from services.portal._display_name import public_display_name, staff_badge
from services.portal._rank_tiers import tier_for_level
from services.portal.avatars import resolve_avatar_url
from services.portal.exclusions import get_exclusion_filters
from services.portal.playback_owner import played_by
from services.portal.title_plays import EpisodeKey, episode_key, find_title_plays
from services.stats_aggregator.users_admin import _get_hidden_users


@dataclass
class _Viewer:
    last_watched_at: datetime
    launches: int = 0
    completions: int = 0
    watched_seconds: int = 0
    # Furthest point of a play, as a share of its runtime.
    reached: float | None = None
    # Longest play imported without a runtime.
    untimed_ticks: int = 0
    episodes: set[EpisodeKey] = field(default_factory=set)

    def add(self, row) -> None:
        self.last_watched_at = max(self.last_watched_at, to_utc(row.last_started_at))
        self.launches += row.launches
        self.completions += row.completions
        self.watched_seconds += row.watched_seconds
        self.untimed_ticks = max(self.untimed_ticks, row.untimed_ticks)
        if row.reached is not None:
            self.reached = max(self.reached or 0, row.reached)
        key = episode_key(row.season_number, row.episode_number, row.item_id)
        if row.completions and key is not None:
            self.episodes.add(key)

    def film_progress(self, runtime_ticks: int) -> int | None:
        """100 only for a film finished: the end can be reached by skipping to it."""
        if self.completions:
            return 100
        reached = self.reached
        if self.untimed_ticks and runtime_ticks:
            reached = max(reached or 0, self.untimed_ticks / runtime_ticks)
        return None if reached is None else min(int(reached * 100), 99)


async def _plays_by_account(db: AsyncSession, clause: ColumnElement[bool]) -> list:
    """The plays ``clause`` selects, added up per account and per file, in one query."""
    timed = PlaybackSession.duration_ticks > 0
    position = func.coalesce(PlaybackSession.position_ticks, 0)
    keys = (
        User.id.label("account_id"),
        PlaybackSession.user_id.label("emby_user_id"),
        func.lower(PlaybackSession.user_name).label("emby_name"),
        PlaybackSession.item_id, PlaybackSession.season_number, PlaybackSession.episode_number,
    )
    return (await db.execute(
        select(
            *keys,
            func.count(PlaybackSession.id).label("launches"),
            func.count(PlaybackCompletion.id).label("completions"),
            func.sum(PlaybackSession.watched_seconds).label("watched_seconds"),
            func.max(PlaybackSession.started_at).label("last_started_at"),
            func.max(PlaybackSession.duration_ticks).label("runtime_ticks"),
            func.max(case((timed, cast(position, Float) / PlaybackSession.duration_ticks))).label("reached"),
            func.max(case((timed, 0), else_=position)).label("untimed_ticks"),
        )
        .join(UserProfile, UserProfile.user_id == User.id)
        .join(PlaybackSession, played_by(PlaybackSession, UserProfile.emby_user_id, User.username))
        # A play is finished once at most: the join repeats none.
        .outerjoin(PlaybackCompletion, PlaybackCompletion.session_id == PlaybackSession.id)
        .where(
            clause,
            UserProfile.deleted_at.is_(None),
            PlaybackSession.user_id.not_in(await _get_hidden_users(db)),
            *await get_exclusion_filters(db),
        )
        .group_by(User.is_active, *keys)
        .order_by(User.is_active.desc(), User.id)
    )).all()


def _by_owner(rows: list) -> dict[int, _Viewer]:
    """One owner per play: a closed account leaves its media server id to the live one."""
    owners: dict[tuple[str, str], int] = {}
    viewers: dict[int, _Viewer] = {}
    for row in rows:  # live accounts first
        if owners.setdefault((row.emby_user_id, row.emby_name), row.account_id) != row.account_id:
            continue
        viewers.setdefault(row.account_id, _Viewer(to_utc(row.last_started_at))).add(row)
    return viewers


async def get_title_viewers(db: AsyncSession, media_type: str, tmdb_id: int, lang: str) -> dict:
    """Everyone who started the title, the latest first; ``completions`` tells who finished
    it, or finished an episode of it. ``CodedError`` when its plays cannot be told apart."""
    plays = await find_title_plays(db, media_type, tmdb_id)
    if plays is None:
        return {"viewers": [], "episodes_available": None}

    rows = await _plays_by_account(db, plays.clause)
    runtime_ticks = max((row.runtime_ticks or 0 for row in rows), default=0)
    viewers = _by_owner(rows)
    profiles = (await db.execute(
        select(UserProfile).where(UserProfile.user_id.in_(viewers))
    )).scalars()
    latest_first = sorted(
        profiles, key=lambda profile: viewers[profile.user_id].last_watched_at, reverse=True,
    )

    is_series = media_type == TMDB_MEDIA_TV
    available = plays.episodes

    def entry(profile: UserProfile) -> dict:
        viewer = viewers[profile.user_id]
        seen = viewer.episodes if available is None else viewer.episodes & available
        if is_series:
            progress = len(seen) * 100 // len(available) if available else None
        else:
            progress = viewer.film_progress(runtime_ticks)
        return {
            "user_id": profile.user_id,
            "display_name": public_display_name(
                profile.display_name, profile.display_name_must_set, profile.user_id, lang,
            ),
            "badge": staff_badge(profile.role),
            "avatar_url": resolve_avatar_url(profile.avatar_url, profile.avatar_custom_path),
            "tier": tier_for_level(profile.level or 1),
            "progress": progress,
            "episodes_seen": len(seen) if is_series else None,
            "completions": viewer.completions,
            "launches": viewer.launches,
            "watched_seconds": viewer.watched_seconds,
            "last_watched_at": viewer.last_watched_at.isoformat(),
        }

    return {
        "viewers": [entry(profile) for profile in latest_first],
        "episodes_available": None if available is None else len(available),
    }
