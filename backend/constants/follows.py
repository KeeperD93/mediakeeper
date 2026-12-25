"""Limits and answer codes of the series a member follows and the films they wait for."""
from typing import Final

# Titles one member can keep of each kind. Checked without a lock: one over does no harm.
MAX_FOLLOWED_PER_MEMBER: Final[int] = 1000
TITLES_PER_PAGE: Final[int] = 50

ERR_TITLE_UNAVAILABLE: Final[str] = "title_unavailable"
ERR_ADULT_HIDDEN: Final[str] = "adult_content_hidden"
ERR_TOO_MANY_SERIES: Final[str] = "too_many_series"
ERR_TOO_MANY_REMINDERS: Final[str] = "too_many_reminders"
ERR_ALREADY_RELEASED: Final[str] = "already_released"
ERR_ALREADY_IN_LIBRARY: Final[str] = "already_available"
