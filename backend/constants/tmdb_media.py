"""TMDB media-type slugs shared by the TMDB service and its route handlers, and the genres and keywords it numbers.

Centralising the ``movie`` / ``tv`` literals so the search/detail endpoints,
the per-type key mapping and the path-param validation cannot drift apart.
Each has one number, whatever the language it is asked in.
"""
from typing import Final

__all__ = [
    "TMDB_GENRE_ACTION",
    "TMDB_GENRE_ADVENTURE",
    "TMDB_GENRE_ANIMATION",
    "TMDB_GENRE_DOCUMENTARY",
    "TMDB_GENRE_FAMILY",
    "TMDB_GENRE_HORROR",
    "TMDB_GENRE_ROMANCE",
    "TMDB_KEYWORD_CHRISTMAS",
    "TMDB_MEDIA_MOVIE",
    "TMDB_MEDIA_TV",
    "TMDB_MEDIA_TYPES",
]

#: TMDB movie segment (endpoint path + ``media_type`` discriminator).
TMDB_MEDIA_MOVIE: Final[str] = "movie"

#: TMDB series segment (endpoint path + ``media_type`` discriminator).
TMDB_MEDIA_TV: Final[str] = "tv"

#: The two media types the app proxies from TMDB; used to validate an
#: incoming ``media_type`` before building an endpoint URL.
TMDB_MEDIA_TYPES: Final[frozenset[str]] = frozenset({TMDB_MEDIA_MOVIE, TMDB_MEDIA_TV})

TMDB_GENRE_ADVENTURE: Final[int] = 12
TMDB_GENRE_ANIMATION: Final[int] = 16
TMDB_GENRE_HORROR: Final[int] = 27
TMDB_GENRE_ACTION: Final[int] = 28
TMDB_GENRE_DOCUMENTARY: Final[int] = 99
TMDB_GENRE_ROMANCE: Final[int] = 10749
TMDB_GENRE_FAMILY: Final[int] = 10751

#: The keyword TMDB names "christmas".
TMDB_KEYWORD_CHRISTMAS: Final[int] = 207317
