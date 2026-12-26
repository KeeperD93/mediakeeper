"""A series that left the libraries before anything kept its number, found again by its name.

The name is only where to look: the titles of the episodes played decide, and in doubt nothing is linked.

  - ``_said``       what the title of an episode says
  - ``_proof``      whether the plays of a name are those of a series of TMDB, and which of them
  - ``_recognise``  the series of TMDB that bear the name
  - ``_lengths``    how long its episodes last, for the plays of an import
  - ``_links``      its plays linked to its number, and how to undo it all
  - ``_pass``       all of them, one after the other, while a full recalculation is awaited
"""
from ._links import NamedSeries, link_plays, unlink_all
from ._pass import count_series_to_find, name_gone_series
from ._proof import Group, PlayedEpisode
from ._recognise import Found, recognise

__all__ = [
    "Found",
    "Group",
    "NamedSeries",
    "PlayedEpisode",
    "count_series_to_find",
    "link_plays",
    "name_gone_series",
    "recognise",
    "unlink_all",
]
