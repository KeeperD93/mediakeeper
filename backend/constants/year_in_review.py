"""The kinds of viewer a year in review tells apart. The portal names them (``portal.wrapped.viewer``)."""
from enum import StrEnum


class ViewerKind(StrEnum):
    NIGHT_OWL = "night_owl"
    EARLY_BIRD = "early_bird"
    MARATHONER = "marathoner"
    NOSTALGIC = "nostalgic"
    GLOBETROTTER = "globetrotter"
    MOVIE_LOVER = "movie_lover"
    SERIES_FAN = "series_fan"
    EXPLORER = "explorer"
    # None of the others, or a year too short to tell.
    OWN_PACE = "own_pace"
