"""What a member picks in a list, as the browser sends it. It is stored, then given back to every
page that shows it: hence one shape, and one size."""
import json
from typing import Annotated, Literal, NotRequired, TypedDict

from pydantic import BeforeValidator, Field

# The genre picker offers 18 genres, two numbers each at most: the cap only bounds a forged payload.
FavoriteGenres = Annotated[list[Annotated[int, Field(gt=0)]], Field(max_length=30)]

# Eight thousand episodes picked one by one.
_MAX_SEASONS_CHARS = 50_000


# Neither takes a field it does not name: they follow the schema they are part of.
class _RequestedSeason(TypedDict):
    season: int
    episodes: Literal["all"] | list[int]


class _TicketSeason(TypedDict):
    season_number: int
    # Left out for the whole season.
    episodes: NotRequired[list[int]]


def _take_little_room(seasons: object) -> object:
    """Measured before anything else: what is too long is refused for that alone."""
    try:
        size = len(json.dumps(seasons))
    except RecursionError as exc:
        raise ValueError("seasons_too_long") from exc
    if size > _MAX_SEASONS_CHARS:
        raise ValueError("seasons_too_long")
    return seasons


# A bare number is a whole season too, as the older requests hold it.
RequestedSeasons = Annotated[list[int | _RequestedSeason], Field(max_length=100), BeforeValidator(_take_little_room)]
TicketSeasons = Annotated[list[_TicketSeason], Field(max_length=100), BeforeValidator(_take_little_room)]
