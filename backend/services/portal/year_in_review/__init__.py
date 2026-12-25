"""A member's year in figures: what they watched, their favourites, what they won.

Worked out on request, nothing is stored, and no rule is its own: the profile page, the
trophies and the statistics each lend theirs, asked about the plays of one year.
"""
from ._announcement import announce_year_in_review
from ._figures import get_year_in_review
from ._rival import get_rival
from ._years import EARLIEST_YEAR

__all__ = ["EARLIEST_YEAR", "announce_year_in_review", "get_rival", "get_year_in_review"]
