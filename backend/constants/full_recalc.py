"""Settings the full recalculation of trophies and XP starts from. Migration 107 sets them, once."""
from typing import Final

# When an installation that has a past was updated: its trophies still wait to be recalculated.
RECALC_AWAITED_KEY: Final[str] = "portal.recalc_awaited_since"
# The first moment the XP ledger kept: what was watched before it had been paid already.
XP_HISTORY_START_KEY: Final[str] = "portal.xp_history_start"
