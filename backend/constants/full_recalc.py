"""What the full recalculation of trophies and XP is known by: its settings, and its refusals.

Migration 107 sets once when the update was, and the first moment of the ledger."""
from datetime import timedelta
from enum import StrEnum
from typing import Final

# When an installation that has a past was updated: its trophies still wait to be recalculated.
RECALC_AWAITED_KEY: Final[str] = "portal.recalc_awaited_since"
# When the history of another tool was first imported since the last recalculation. What it proves waits to be given, or
# dated anew: apart from the update, as nothing is taken back for it.
HISTORY_IMPORTED_KEY: Final[str] = "portal.history_imported_since"
# The first moment the XP ledger kept: what was watched before it had been paid already.
XP_HISTORY_START_KEY: Final[str] = "portal.xp_history_start"
# When each series that left before its number was kept was last looked for, by name, and how many plays that left without
# one. There as soon as the search is begun, which goes on to its end.
NAMED_SERIES_ASKED_KEY: Final[str] = "portal.named_series_asked"

# The simulation, the application or the undoing that goes on, as JSON, and nothing once it is over: one still there
# when nothing runs was cut by a restart.
RECALC_RUNNING_KEY: Final[str] = "portal.full_recalc_running"

# In the journal of a member, the rows of watch XP that alone told of a play that is gone (``trophy_rules._doubts``).
LAST_TRACES: Final[str] = "last_traces"

# What is refused while everything is recalculated, and a recalculation while something of that is not over.
RECALCULATION_RUNNING: Final[str] = "recalculation_running"
RECALCULATION_WAITED: Final[str] = "recalculation_waited"
# The check of everybody at once, that would date from today all that a recalculation is awaited for, and tell of it.
RECALCULATION_AWAITED: Final[str] = "recalculation_awaited"

# Why one is not applied. Nothing is written, but for an uncertain one: its commit failed to answer and may have
# written everything.
PORTAL_OPEN: Final[str] = "portal_open"
ZONE_NOT_CHOSEN: Final[str] = "zone_not_chosen"
SIMULATION_STALE: Final[str] = "simulation_stale"
MONTH_TURNED: Final[str] = "month_turned"
PLAN_CHANGED: Final[str] = "plan_changed"
BACKUP_INCOMPLETE: Final[str] = "backup_incomplete"
APPLY_FAILED: Final[str] = "apply_failed"
APPLY_UNCERTAIN: Final[str] = "apply_uncertain"
# The same of what undoes one, that needs nothing but a closed portal and what everybody had before.
NOTHING_TO_UNDO: Final[str] = "nothing_to_undo"
UNDO_FAILED: Final[str] = "undo_failed"
UNDO_UNCERTAIN: Final[str] = "undo_uncertain"

# One at a time, whichever it is, and whoever asks.
ALREADY_RUNNING: Final[str] = "already_running"
NO_SIMULATION: Final[str] = "no_simulation"
# What nothing foresaw: the log has it.
RECALCULATION_BROKE: Final[str] = "recalculation_broke"

# How long what everybody had before the last one is kept, for an admin to take it back.
UNDO_KEPT_FOR: Final[timedelta] = timedelta(days=30)


class Step(StrEnum):
    """What a recalculation is doing."""

    # For what had begun before it to be over.
    WAITING = "waiting"
    PLANNING = "planning"
    BACKING_UP = "backing_up"
    WRITING = "writing"
    # Whoever finished a play meanwhile: their check was skipped.
    CHECKING = "checking"


class Work(StrEnum):
    """What an admin asks for."""

    SIMULATE = "simulate"
    APPLY = "apply"
    UNDO = "undo"


class WorkState(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    # By a restart: it goes no further.
    INTERRUPTED = "interrupted"


class TakenBecause(StrEnum):
    """Why a trophy goes: the sentence of the screen, with what was found and what is asked for."""

    FILMS = "films"
    SERIES = "series"
    REWATCHED = "rewatched"
    GENRES = "genres"
    # Those with enough titles each, not those found.
    MASTERED_GENRES = "mastered_genres"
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
