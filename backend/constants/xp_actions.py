"""The actions that earn XP, under the names the ledger keeps them by."""
from typing import Final

# What ranks a player on the monthly leaderboard: what they did, not what they
# were rewarded. Listed by hand so a future reward never joins the ranking by
# default; trophy and admin XP still count towards the level.
ACTIVITY_XP_ACTIONS: Final = ("watch_movie", "watch_episode", "daily_login", "request_created")

# A trophy adds one ledger row, found again under this action and its reference.
ACHIEVEMENT_XP_ACTION: Final[str] = "achievement_unlocked"

# What a bonus can multiply. An event created earlier may still be limited to an action
# that has stopped earning anything.
BOOSTABLE_XP_ACTIONS: Final = (ACHIEVEMENT_XP_ACTION, *ACTIVITY_XP_ACTIONS)
