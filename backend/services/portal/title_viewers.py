"""Who watched a title, and how far: what an administrator reads on its page.

Same figures as Statistics for the plays it counts: a launch is one play of the history, the
time is the measured one, never the clock. Watched means finished, as ``PlaybackCompletion``
records it: a title ticked by hand in the media server was not played.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import ColumnElement, Float, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from constants.playback import IMPORTED_SESSION_KEY_PREFIXES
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
from services.portal.title_plays import (
    EpisodeKey,
    film_candidates,
    film_plays,
    find_title,
    held_episodes,
    series_candidates,
    series_plays,
    watched_episode,
)
from services.stats_aggregator.users_admin import _get_hidden_users


@dataclass
class _Viewer:
    last_watched_at: datetime
    launches: int = 0
    completions: int = 0
    imported: int = 0
    watched_seconds: int = 0
    # Furthest point of a play, as a share of its runtime.
    reached: float | None = None
    episodes: set[EpisodeKey] = field(default_factory=set)

    def add(self, row) -> None:
        self.last_watched_at = max(self.last_watched_at, to_utc(row.last_started_at))
        self.launches += row.launches
        self.completions += row.completions
        self.imported += row.imported
        self.watched_seconds += row.watched_seconds
        if row.reached is not None:
            self.reached = max(self.reached or 0, row.reached)

    @property
    def end_unknown(self) -> bool:
        """Imported plays come without a runtime: nothing tells one watched to its end."""
        return self.imported > 0 and self.completions == 0

    def film_progress(self) -> int | None:
        """100 only for a film finished: the end can be reached by skipping to it."""
        if self.completions:
            return 100
        return None if self.reached is None else min(int(self.reached * 100), 99)


async def _plays_by_account(db: AsyncSession, clause: ColumnElement[bool]) -> list:
    """The plays ``clause`` selects, added up per account, file and runtime, in one query."""
    imported = or_(*(
        PlaybackSession.session_key.startswith(prefix, autoescape=True)
        for prefix in IMPORTED_SESSION_KEY_PREFIXES
    ))
    lowered_name = func.lower(PlaybackSession.user_name)
    named = lowered_name == func.lower(User.username)
    keys = (
        User.id.label("account_id"), User.is_active, named.label("named"),
        PlaybackSession.user_id.label("emby_user_id"), lowered_name.label("emby_name"),
        PlaybackSession.item_id, PlaybackSession.item_name, PlaybackSession.series_name,
        PlaybackSession.season_number, PlaybackSession.episode_number,
        PlaybackSession.file_name, PlaybackSession.duration_ticks.label("runtime_ticks"),
    )
    reached = cast(func.coalesce(PlaybackSession.position_ticks, 0), Float) / PlaybackSession.duration_ticks
    return (await db.execute(
        select(
            *keys,
            func.count(PlaybackSession.id).label("launches"),
            func.count(PlaybackCompletion.id).label("completions"),
            func.sum(case((imported, 1), else_=0)).label("imported"),
            func.sum(PlaybackSession.watched_seconds).label("watched_seconds"),
            func.max(PlaybackSession.started_at).label("last_started_at"),
            func.max(case((PlaybackSession.duration_ticks > 0, reached))).label("reached"),
        )
        .join(UserProfile, UserProfile.user_id == User.id)
        .join(PlaybackSession, played_by(PlaybackSession, UserProfile.emby_user_id, User.username))
        # A play is finished once at most: the join repeats none.
        .outerjoin(PlaybackCompletion, PlaybackCompletion.session_id == PlaybackSession.id)
        .where(
            clause,
            # An empty id links nobody: only the name can claim such a play.
            or_(PlaybackSession.user_id != "", named),
            PlaybackSession.user_id.not_in(await _get_hidden_users(db)),
            *await get_exclusion_filters(db),
        )
        .group_by(*keys)
    )).all()


def _owned(rows: list) -> list:
    """Each play under one account, or none when several could claim it.

    ``played_by`` settles it between live accounts, but also answers for the closed ones,
    kept here because their owners did watch the title. Among the accounts of one id, the
    sign-in name on the play decides, then being the only live one. A play that names a
    closed account while another is live could be of either: nobody is shown.
    """
    claims = defaultdict(dict)
    for row in rows:
        claims[row.emby_user_id, row.emby_name][row.account_id] = row

    owners = {}
    for play, accounts in claims.items():
        holders = accounts.values()
        live = [row for row in holders if row.is_active]
        named = [row for row in holders if row.named]
        best = named or live or list(holders)
        if len(best) == 1 and (not live or best[0].is_active):
            owners[play] = best[0].account_id
    return [row for row in rows if owners.get((row.emby_user_id, row.emby_name)) == row.account_id]


async def get_title_viewers(db: AsyncSession, media_type: str, tmdb_id: int, lang: str) -> dict:
    """Everyone who started the title, the latest first; ``completions`` tells who finished
    it, or finished an episode of it. ``CodedError`` when its plays cannot be told apart."""
    title = await find_title(db, media_type, tmdb_id)
    if not title.ids:
        return {"viewers": [], "episodes_available": None}

    is_series = media_type == TMDB_MEDIA_TV
    if is_series:
        held = await held_episodes(db, title)
        rows = series_plays(title, held, _owned(await _plays_by_account(db, series_candidates(title, held))))
        available = {episode.key for episode in held.values()} - {None}
    else:
        rows = await film_plays(db, title, _owned(await _plays_by_account(db, film_candidates(title))))
        available = None

    viewers: dict[int, _Viewer] = {}
    for row in rows:
        viewer = viewers.setdefault(row.account_id, _Viewer(to_utc(row.last_started_at)))
        viewer.add(row)
        if is_series and row.completions:
            viewer.episodes.add(watched_episode(held, row))

    profiles = (await db.execute(
        select(UserProfile).where(UserProfile.user_id.in_(viewers), UserProfile.deleted_at.is_(None))
    )).scalars()
    latest_first = sorted(
        profiles, key=lambda profile: viewers[profile.user_id].last_watched_at, reverse=True,
    )

    def entry(profile: UserProfile) -> dict:
        viewer = viewers[profile.user_id]
        seen = progress = None
        if not is_series:
            progress = viewer.film_progress()
        elif not viewer.end_unknown:
            seen = len(viewer.episodes & available)
            progress = seen * 100 // len(available) if available else None
        return {
            "user_id": profile.user_id,
            "display_name": public_display_name(
                profile.display_name, profile.display_name_must_set, profile.user_id, lang,
            ),
            "badge": staff_badge(profile.role),
            "avatar_url": resolve_avatar_url(profile.avatar_url, profile.avatar_custom_path),
            "tier": tier_for_level(profile.level or 1),
            "progress": progress,
            "episodes_seen": seen,
            "completions": viewer.completions,
            "imported": viewer.imported,
            "launches": viewer.launches,
            "watched_seconds": viewer.watched_seconds,
            "last_watched_at": viewer.last_watched_at.isoformat(),
        }

    return {
        "viewers": [entry(profile) for profile in latest_first],
        "episodes_available": None if available is None else len(available),
    }
