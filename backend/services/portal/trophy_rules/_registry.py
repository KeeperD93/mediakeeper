"""Every rule, by the ``condition_type`` it answers for, or by the id of the one trophy it judges."""
from ._account import RULES as _ACCOUNT
from ._calendar import RULES as _CALENDAR
from ._company import RULES as _COMPANY
from ._endurance import RULES as _ENDURANCE
from ._held import MASTERIES, STANDING_RULES
from ._player import Need, Rule
from ._series import RULES as _SERIES
from ._titles import RULES as _TITLES
from ._viewing import RULES as _VIEWING

_EVERY_RULE = {
    **_VIEWING, **_TITLES, **_CALENDAR, **_ENDURANCE, **_COMPANY, **_SERIES, **_ACCOUNT, **STANDING_RULES,
}
# Trophies given by one check are announced in this order. Veteran (``profile_level``) reads the
# level those before it have just raised, never the ones after it: moving a rule could move a tier.
_ORDER = (
    "watch_movies", "watch_series", "audio_languages", "original_languages", "subtitle_languages",
    "rewatch_count", "genre_diversity", "requests_created", "chat_messages", "season_binge", "library_explorer",
    "night_watch", "marathon_hours", "weekend_plays", "speed_runner", "binge_session",
    "secret_early_bird", "secret_newyear", "secret_friday13", "secret_halloween",
    "secret_valentine", "secret_easter", "secret_christmas", "secret_indecisive", "secret_summer",
    "secret_ghost", "secret_countdown", "secret_sunday", "secret_butterfly", "secret_triple",
    "secret_gourmet", "streak_days", "secret_dedication", "secret_lonely",
    "leaderboard_top10", "leaderboard_top5", "leaderboard_top3", "leaderboard_first",
    "achievements_unlocked", "profile_level",
    "avatar_changed", "member_years", "title_equipped", "tickets_created", "total_watch_hours",
    "requests_approved", "genre_master", "events_created", "surprise_used", "series_completed",
    "decades_watched", "lists_public_created", "lists_max_items", "polls_answered",
    "secret_first_play", "secret_classic", "secret_nostalgia", "secret_double", "secret_4k",
    "secret_bilingual", "secret_bgNoise", "secret_ultramarathon", "secret_zapper",
    "secret_ultimate_collector", "secret_purist", "secret_sync", "secret_allnight",
    "secret_no_life", "secret_king", "secret_pilot", "secret_pipi", "secret_late", "secret_total",
)

RULES: dict[str, Rule] = {
    **{key: _EVERY_RULE[key] for key in _ORDER},
    **_EVERY_RULE,  # a rule missing from the order is still asked, after the others
    **MASTERIES,
}

# Those that do not wait for a play, for what a member does beside watching: a message, a request, a list. A month that
# ends gives those of the ranking, to somebody who may watch nothing. The others follow the end of a play, and read the
# history of everybody: asked at each message, they held the portal back.
BESIDE_WATCHING = frozenset(
    key for key, rule in RULES.items() if rule.needs <= {Need.COUNTERS, Need.PROFILE, Need.PODIUMS}
)


def rule_key(achievement_id: str, condition_type: str) -> str | None:
    """The key of the rule a trophy follows, its own id first; ``None`` when nothing judges it."""
    return next((key for key in (achievement_id, condition_type) if key in RULES), None)
