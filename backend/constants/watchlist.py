"""The keys the watchlist stores its data under in ``watchlist_scans``.

One row per category. Two of them only cache what the media server and TMDB
already know, so they can be dropped and rebuilt; the other two hold the user's
own choices and never may be.
"""
from typing import Final

__all__ = [
    "CALENDAR_KEY_PREFIX",
    "IGNORED_KEY",
    "SCAN_RESULTS_KEY",
    "TRACKED_KEY",
]

#: Upcoming releases of one month, keyed ``calendar.YYYY-MM``. Cache: rebuilt on
#: the next read of that month.
CALENDAR_KEY_PREFIX: Final[str] = "calendar."

#: Latest series scan (missing and upcoming episodes). Cache: rebuilt by the
#: scheduled watchlist scan.
SCAN_RESULTS_KEY: Final[str] = "scan_results"

#: Series the user follows, by TMDB id. Their own choice, never a cache.
TRACKED_KEY: Final[str] = "tracked"

#: Episodes the user set aside, by TMDB id. Their own choice, never a cache.
IGNORED_KEY: Final[str] = "ignored"
