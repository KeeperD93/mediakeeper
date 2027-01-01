"""Why the relink of a recreated title left it aside, and what found the others.

The repair reports one of these per title it refuses to pair, the Statistics
tools card words them for the admin. Centralised so the service and the
interface cannot drift apart on a rename.
"""
from typing import Final

__all__ = [
    "SERIES_NOT_FOUND",
    "SEVERAL_SERIES",
    "EPISODE_NOT_FOUND",
    "MOVIE_NOT_FOUND",
    "SEVERAL_MOVIES",
    "TITLE_UNCERTAIN",
    "ONLY_A_COPY",
    "NOTHING_TO_MATCH_ON",
    "LOOKUP_FAILED",
    "BY_NAME",
    "BY_FILES",
]

#: No series carries that name any more.
SERIES_NOT_FOUND: Final[str] = "series_not_found"

#: Several carry it, and nothing tells which was played.
SEVERAL_SERIES: Final[str] = "several_series"

#: The series was found, but it no longer lists that season and episode number,
#: or it lists it twice and the two cannot be told apart.
EPISODE_NOT_FOUND: Final[str] = "episode_not_found"

#: No film carries that name any more.
MOVIE_NOT_FOUND: Final[str] = "movie_not_found"

#: Several carry it, and nothing tells which was played.
SEVERAL_MOVIES: Final[str] = "several_movies"

#: One title carries that name, but nothing proves it is the one that was played,
#: or something says otherwise; the id may also have served two titles.
TITLE_UNCERTAIN: Final[str] = "title_uncertain"

#: Only a copy holds its files, that was there beside it: the one played can still come back.
ONLY_A_COPY: Final[str] = "only_a_copy"

#: The row holds neither a series name nor a title: nothing to search on.
NOTHING_TO_MATCH_ON: Final[str] = "nothing_to_match_on"

#: The media server could not be asked (network, HTTP error) for this row.
LOOKUP_FAILED: Final[str] = "lookup_failed"

# What told a series that was found again, kept in the journal of the relink.

#: The only one of that name, proved by its episodes.
BY_NAME: Final[str] = "name"

#: Whatever its name: it holds the very files that were played.
BY_FILES: Final[str] = "files"
