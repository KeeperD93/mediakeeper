"""Settings the full recalculation of trophies and XP starts from. Migration 107 sets the first two, once."""
from typing import Final

# When an installation that has a past was updated: its trophies still wait to be recalculated.
RECALC_AWAITED_KEY: Final[str] = "portal.recalc_awaited_since"
# The first moment the XP ledger kept: what was watched before it had been paid already.
XP_HISTORY_START_KEY: Final[str] = "portal.xp_history_start"
# When each series that left before its number was kept was last looked for, by name, and how many plays that left without
# one. There as soon as the search is begun, which goes on to its end.
NAMED_SERIES_ASKED_KEY: Final[str] = "portal.named_series_asked"
