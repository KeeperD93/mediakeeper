"""Pause days of the day streaks: who declared them, their limits, the refusals sent to the client."""
from datetime import date
from typing import Final

ORIGIN_MANUAL: Final[str] = "manual"
ORIGIN_AUTO: Final[str] = "auto"

# Bounds of a period: the pause days are spelled out one by one on each read.
FIRST_PAUSE_DAY: Final[date] = date(2000, 1, 1)
MAX_PAUSE_DAYS: Final[int] = 366
MAX_PAUSE_DAYS_AHEAD: Final[int] = 90

PAUSE_END_BEFORE_START: Final[str] = "pause_end_before_start"
PAUSE_OUT_OF_RANGE: Final[str] = "pause_out_of_range"
PAUSE_TOO_LONG: Final[str] = "pause_too_long"
PAUSE_NOT_FOUND: Final[str] = "pause_not_found"
