"""Shared helpers for les achievements (package split, Rule 9 <= 300 lines)."""
from ._playback import (
    PlayerIdentity,
    _build_pause_user_filter,
    _build_playback_user_filter,
    _normalize_library_name,
    _player_identity,
    _session_duration_seconds,
)
from ._progress import (
    MAX_PINNED_BADGES,
    _enforce_user_achievement_uniqueness,
    _get_user_achievement_row,
    _grant_xp,
    _load_user_achievement_map,
    update_progress,
)

__all__ = [
    "MAX_PINNED_BADGES",
    "update_progress",
    "_grant_xp",
    "_load_user_achievement_map",
    "_get_user_achievement_row",
    "_enforce_user_achievement_uniqueness",
    "PlayerIdentity",
    "_player_identity",
    "_build_playback_user_filter",
    "_build_pause_user_filter",
    "_session_duration_seconds",
    "_normalize_library_name",
]
