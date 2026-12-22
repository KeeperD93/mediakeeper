"""Why the relink of a recreated title left a row aside.

The repair reports one of these per row it refuses to pair, the Statistics
tools card words them for the admin. Centralised so the service and the
interface cannot drift apart on a rename.
"""
from typing import Final

__all__ = [
    "SERIES_NOT_FOUND",
    "EPISODE_NOT_FOUND",
    "MOVIE_NOT_FOUND",
    "TITLE_UNCERTAIN",
    "NOTHING_TO_MATCH_ON",
    "LOOKUP_FAILED",
]

#: No single series carries that name any more — none at all, or several.
SERIES_NOT_FOUND: Final[str] = "series_not_found"

#: The series was found, but it no longer lists that season and episode number,
#: or it lists it twice and the two cannot be told apart.
EPISODE_NOT_FOUND: Final[str] = "episode_not_found"

#: No single film carries that name any more — none at all, or several.
MOVIE_NOT_FOUND: Final[str] = "movie_not_found"

#: One title carries that name, but nothing proves it is the one that was played:
#: neither its file nor its runtime is known, or one of them says otherwise.
TITLE_UNCERTAIN: Final[str] = "title_uncertain"

#: The row holds neither a series name nor a title: nothing to search on.
NOTHING_TO_MATCH_ON: Final[str] = "nothing_to_match_on"

#: The media server could not be asked (network, HTTP error) for this row.
LOOKUP_FAILED: Final[str] = "lookup_failed"
