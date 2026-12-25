"""A series that left the libraries before anything kept its number, found again by its name.

The name is only where to look: the titles of the episodes played decide, and in doubt nothing is linked.

  - ``_said``       what the title of an episode says
  - ``_proof``      whether the plays of a name are those of a series of TMDB, and which of them
  - ``_recognise``  the series of TMDB that bear the name
"""
from ._proof import Group, PlayedEpisode
from ._recognise import Found, recognise

__all__ = ["Found", "Group", "PlayedEpisode", "recognise"]
