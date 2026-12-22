"""Every rule, by the ``condition_type`` it answers for, or by the id of the one trophy it judges."""
from ._account import RULES as _ACCOUNT
from ._calendar import RULES as _CALENDAR
from ._company import RULES as _COMPANY
from ._endurance import RULES as _ENDURANCE
from ._held import LAST_RULES, STANDING_RULES
from ._player import Rule
from ._series import RULES as _SERIES
from ._titles import RULES as _TITLES
from ._viewing import RULES as _VIEWING

_DIRECT = {**_VIEWING, **_TITLES, **_CALENDAR, **_ENDURANCE, **_COMPANY, **_SERIES, **_ACCOUNT}
# Veteran reads the level, which the trophies given before it have just raised. The XP of
# these has always reached it at the next check instead: a change of order would move a tier.
_AFTER_VETERAN = frozenset({
    "avatar_changed", "member_years", "title_equipped", "tickets_created", "total_watch_hours",
    "requests_approved", "genre_master", "events_created", "surprise_used", "series_completed",
    "decades_watched", "lists_public_created", "lists_max_items",
    "secret_first_play", "secret_classic", "secret_nostalgia", "secret_double", "secret_4k",
    "secret_bilingual", "secret_bgNoise", "secret_ultramarathon", "secret_zapper", "secret_purist",
    "secret_sync", "secret_allnight", "secret_no_life", "secret_king", "secret_pilot",
    "secret_pipi", "secret_late",
})

# Asked in this order.
RULES: dict[str, Rule] = {
    **{key: rule for key, rule in _DIRECT.items() if key not in _AFTER_VETERAN},
    **STANDING_RULES,
    **{key: rule for key, rule in _DIRECT.items() if key in _AFTER_VETERAN},
    **LAST_RULES,
}


def rule_key(achievement_id: str, condition_type: str) -> str | None:
    """The key of the rule a trophy follows, its own id first; ``None`` when nothing judges it."""
    return next((key for key in (achievement_id, condition_type) if key in RULES), None)
