"""What the full recalculation of trophies and XP is known by: its settings, that migration 107 sets once, and its refusals."""
from typing import Final

# When an installation that has a past was updated: its trophies still wait to be recalculated.
RECALC_AWAITED_KEY: Final[str] = "portal.recalc_awaited_since"
# The first moment the XP ledger kept: what was watched before it had been paid already.
XP_HISTORY_START_KEY: Final[str] = "portal.xp_history_start"

# What is refused while everything is recalculated, and a recalculation while something of that is not over.
RECALCULATION_RUNNING: Final[str] = "recalculation_running"
RECALCULATION_WAITED: Final[str] = "recalculation_waited"
