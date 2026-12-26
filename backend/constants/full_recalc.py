"""What the full recalculation of trophies and XP is known by: its settings, the first two set once by migration 107, and its refusals."""
from datetime import timedelta
from enum import StrEnum
from typing import Final

# When an installation that has a past was updated: its trophies still wait to be recalculated.
RECALC_AWAITED_KEY: Final[str] = "portal.recalc_awaited_since"
# The first moment the XP ledger kept: what was watched before it had been paid already.
XP_HISTORY_START_KEY: Final[str] = "portal.xp_history_start"
# When each series that left before its number was kept was last looked for, by name, and how many plays that left without
# one. There as soon as the search is begun, which goes on to its end.
NAMED_SERIES_ASKED_KEY: Final[str] = "portal.named_series_asked"

# What is refused while everything is recalculated, and a recalculation while something of that is not over.
RECALCULATION_RUNNING: Final[str] = "recalculation_running"
RECALCULATION_WAITED: Final[str] = "recalculation_waited"

# How long what everybody had before the last one is kept, for an admin to take it back.
UNDO_KEPT_FOR: Final[timedelta] = timedelta(days=30)


class TakenBecause(StrEnum):
    """Why a trophy goes: the sentence of the screen, with what was found and what is asked for."""

    FILMS = "films"
    SERIES = "series"
    REWATCHED = "rewatched"
    GENRES = "genres"
    DECADES = "decades"
    DAYS = "days"
    WEEKEND = "weekend"
    RUN_OF_DAYS = "run_of_days"
    NIGHTS = "nights"
    LONG_DAYS = "long_days"
    HOURS = "hours"
    WHOLE_ON_THE_DAY = "whole_on_the_day"
    EVENINGS = "evenings"
    LEVEL = "level"
    TROPHIES_LEFT = "trophies_left"
    BEFORE_THE_MEASURE = "before_the_measure"
    NOT_ON_CHRISTMAS_DAY = "not_on_christmas_day"
    # What was enough when it was won is there, and is not enough any more.
    MORE_IS_ASKED = "more_is_asked"
    CONDITION_NOT_MET = "condition_not_met"


class KeptBecause(StrEnum):
    """Why one that is no longer proved stays."""

    # Whatever the player did.
    MORE_IS_ASKED = "more_is_asked"
    ANOTHER_LANGUAGE_COUNTED = "another_language_counted"
    PROOF_NOT_KEPT = "proof_not_kept"
    PROOF_GONE = "proof_gone"
    WON_OTHERWISE = "won_otherwise"
    RANKING_CHANGED_SINCE = "ranking_changed_since"
    NEVER_WRONG = "never_wrong"
    # For this player.
    GIFT = "gift"
    NO_XP_ROW = "no_xp_row"
    UNDATED = "undated"
    WON_WITH_THESE_RULES = "won_with_these_rules"
    # Time watched, or shared, that was measured when it was won.
    WON_SINCE_THE_MEASURE = "won_since_the_measure"
    ALREADY_RECALCULATED = "already_recalculated"
    # The doubt is theirs.
    MAY_HAVE_COUNTED = "may_have_counted"
    A_HIGHER_TIER_STAYS = "a_higher_tier_stays"
    PLAYS_LOST = "plays_lost"
    PLAYS_ERASED = "plays_erased"
    BEFORE_PAUSES_WERE_KEPT = "before_pauses_were_kept"
    WON_ON_ANOTHER_CLOCK = "won_on_another_clock"
