"""Streaming platforms the portal has a card for, by the name its interface knows them under."""
from typing import Final, NamedTuple

from constants.countries import FRANCE


class Platform(NamedTuple):
    #: Its numbers on TMDB: some services bear one per group of countries.
    ids: tuple[int, ...]
    #: The only country it is shown in; none, wherever TMDB knows of it.
    only_in: str | None = None


PLATFORMS: Final[dict[str, Platform]] = {
    "netflix": Platform((8,)),
    "prime": Platform((119, 9)),
    "disney": Platform((337,)),
    "max": Platform((1899,)),
    "apple": Platform((350,)),
    "paramount": Platform((531, 1770)),
    "crunchyroll": Platform((283,)),
    "adn": Platform((415,), FRANCE),
    "canal": Platform((381,), FRANCE),
    "arte": Platform((234,), FRANCE),
    "mubi": Platform((11,)),
    "tf1plus": Platform((1754,), FRANCE),
    "hulu": Platform((15,)),
}

#: Shown in a country it does not serve, with the catalog of another one.
FOREIGN_CATALOGS: Final[dict[tuple[str, str], str]] = {(FRANCE, "hulu"): "US"}
