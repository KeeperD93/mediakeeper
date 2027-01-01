"""Rule by rule, what the recalculation may take back, and what the screen says of it.

Every rule has one line, in one table or the other: why a trophy it no longer gives goes, or never does.
"""
from constants.full_recalc import KeptBecause, TakenBecause
from services.portal.achievements_required import COLLECTOR, ULTIMATE
from services.portal.trophy_rules import COMPETITOR_POSITIONS
from services.portal.trophy_rules._held import MASTERIES, VETERAN

# Judged on measured plays alone. Won before the measure, on estimates, they go with neither doubt nor missing
# XP row to hold them back, and come back to whoever has earned them since; won after it, they always stay.
ENDURANCE = frozenset({
    "secret_no_life", "secret_allnight", "secret_ultramarathon", "secret_bgNoise",
    "secret_sync", "secret_lonely", "secret_ghost", "secret_double",
})

# Earned by holding others, or by the level: judged once all the rest is.
STANDING = frozenset({VETERAN, COLLECTOR, ULTIMATE, *MASTERIES})

TAKEN_BECAUSE: dict[str, TakenBecause] = {
    "watch_movies": TakenBecause.FILMS,
    "watch_series": TakenBecause.SERIES,
    "rewatch_count": TakenBecause.REWATCHED,
    "genre_diversity": TakenBecause.GENRES,
    "genre_master": TakenBecause.MASTERED_GENRES,
    "decades_watched": TakenBecause.DECADES,
    "speed_runner": TakenBecause.DAYS,
    "binge_session": TakenBecause.DAYS,
    "weekend_plays": TakenBecause.WEEKEND,
    "streak_days": TakenBecause.RUN_OF_DAYS,
    "night_watch": TakenBecause.NIGHTS,
    "marathon_hours": TakenBecause.LONG_DAYS,
    "total_watch_hours": TakenBecause.HOURS,
    "season_binge": TakenBecause.WHOLE_ON_THE_DAY,
    "series_completed": TakenBecause.WHOLE_ON_THE_DAY,
    "events_created": TakenBecause.EVENINGS,
    "secret_christmas": TakenBecause.NOT_ON_CHRISTMAS_DAY,
    **dict.fromkeys(ENDURANCE, TakenBecause.BEFORE_THE_MEASURE),
    **dict.fromkeys(STANDING, TakenBecause.TROPHIES_LEFT),
    VETERAN: TakenBecause.LEVEL,
    **dict.fromkeys((
        "secret_nostalgia", "secret_zapper", "secret_indecisive", "secret_pipi", "secret_butterfly", "secret_classic",
        "secret_triple", "secret_late", "secret_bilingual", "secret_4k", "secret_early_bird", "secret_newyear",
        "secret_countdown", "secret_friday13", "secret_halloween", "secret_valentine", "secret_easter", "secret_summer",
        "secret_gourmet", "secret_sunday", "secret_pilot",
    ), TakenBecause.CONDITION_NOT_MET),
}

# A new rule, or what is left of the past, says nothing of how these were won.
NEVER_TAKEN: dict[str, KeptBecause] = {
    # The number asked for went up since.
    "secret_dedication": KeptBecause.MORE_IS_ASKED,
    "requests_created": KeptBecause.MORE_IS_ASKED,
    "requests_approved": KeptBecause.MORE_IS_ASKED,
    # It counted the languages heard, as its text said, and counts those of the originals.
    "original_languages": KeptBecause.ANOTHER_LANGUAGE_COUNTED,
    # What was heard, or read on the screen, was not kept.
    "audio_languages": KeptBecause.PROOF_NOT_KEPT,
    "secret_purist": KeptBecause.PROOF_NOT_KEPT,
    "subtitle_languages": KeptBecause.PROOF_NOT_KEPT,
    # Another picture, another title, messages that got old, a list shared no more, a library made since.
    "avatar_changed": KeptBecause.PROOF_GONE,
    "title_equipped": KeptBecause.PROOF_GONE,
    "chat_messages": KeptBecause.PROOF_GONE,
    "lists_public_created": KeptBecause.PROOF_GONE,
    "lists_max_items": KeptBecause.PROOF_GONE,
    "library_explorer": KeptBecause.PROOF_GONE,
    "secret_total": KeptBecause.PROOF_GONE,
    # Earlier, it went to the most hours, that nothing adds up any more.
    "secret_king": KeptBecause.WON_OTHERWISE,
    # A rival gone private, or back from it, ranks the months gone by again, and leaves no trace of when.
    **dict.fromkeys(COMPETITOR_POSITIONS, KeptBecause.RANKING_CHANGED_SINCE),
    # Nobody has them by mistake.
    "secret_first_play": KeptBecause.NEVER_WRONG,
    "member_years": KeptBecause.NEVER_WRONG,
    "tickets_created": KeptBecause.NEVER_WRONG,
    "surprise_used": KeptBecause.NEVER_WRONG,
    "polls_answered": KeptBecause.NEVER_WRONG,
}
