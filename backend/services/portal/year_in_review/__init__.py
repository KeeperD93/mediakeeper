"""A member's year in figures: what they watched, their favourites, what they won.

Worked out on request, nothing is stored, and no rule is its own: the profile page, the
trophies and the statistics each lend theirs, asked about the plays of one year.
"""
from ._figures import get_year_in_review
from ._years import EARLIEST_YEAR

__all__ = ["EARLIEST_YEAR", "get_year_in_review"]
