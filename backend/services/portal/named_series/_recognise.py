"""Finds the series of TMDB the episodes played under a name are of: those that bear this name, then the titles decide."""
import re
from collections.abc import Awaitable, Callable, Collection, Sequence
from typing import NamedTuple

from services.title_evidence import plain

from ._proof import LEAST_EPISODES, Candidate, Group, Place, plays_of

# ``ask(path, language, **parameters)``: what TMDB answers, empty for what it does not know.
type Ask = Callable[..., Awaitable[dict]]
type Listing = dict[Place, dict]

# Past that, the name says too little to read the titles of each.
_MOST_CANDIDATES = 5
# What another source adds to a name: « Test Series (2005) », « Test Series (US) ».
_YEAR_OR_COUNTRY = re.compile(r"\s*\((?:(?:19|20)\d\d|[A-Za-z]{2,3})\)\s*$")


class Found(NamedTuple):
    tmdb_id: int
    # What the search said of it, empty for a number that was known.
    details: dict
    # Those that had no series.
    plays: Collection[int]
    # How long each episode lasts, as TMDB says it.
    minutes: dict[Place, int]
    # Those of the series that had one as well.
    every_play: Collection[int]


async def recognise(ask: Ask, group: Group, languages: Sequence[str], known: Collection[int] = ()) -> list[Found]:
    """``known``: the numbers this name had. It is looked for all the same: some may have watched another series of the name.
    ``languages``: those the titles may be in, the likeliest first."""
    if not group.without_series or len({play.place for play in group.plays if play.place and group.tells(play)}) < LEAST_EPISODES:
        return []
    bearers = await _bearers(ask, group.name, languages)
    return [] if bearers is None else await _proved_among(ask, group, languages, dict.fromkeys(known, {}) | bearers)


async def _bearers(ask: Ask, name: str, languages: Sequence[str]) -> dict[int, dict] | None:
    """``None`` when too many bear it."""
    for wanted in filter(plain, dict.fromkeys((name, _YEAR_OR_COUNTRY.sub("", name)))):
        found: dict[int, dict] = {}
        for language in languages:
            for series in (await ask("/search/tv", language, query=wanted)).get("results") or ():
                if plain(wanted) in (plain(series.get("name")), plain(series.get("original_name"))):
                    found.setdefault(series["id"], series)
        if found:
            return found if len(found) <= _MOST_CANDIDATES else None
    return {}


async def _proved_among(ask: Ask, group: Group, languages: Sequence[str], series: dict[int, dict]) -> list[Found]:
    candidates, minutes = {}, {}
    for number in series:
        candidates[number], minutes[number] = await _read(ask, number, group, languages)
    return [
        Found(number, series[number], theirs, minutes[number], plays)
        for number, plays in plays_of(candidates).items() if (theirs := plays & group.without_series)
    ]


async def _read(ask: Ask, tmdb_id: int, group: Group, languages: Sequence[str]) -> tuple[Candidate, dict[Place, int]]:
    """Every season played, and in another language those where a title remains to be known. Then how long each episode lasts."""
    listings: list[Listing] = []
    seasons = group.seasons
    candidate = Candidate(group, [])
    for language in languages:
        listing: Listing = {}
        for season in seasons:
            for episode in (await ask(f"/tv/{tmdb_id}/season/{season}", language)).get("episodes") or ():
                listing[season, episode.get("episode_number")] = episode
        listings.append(listing)
        candidate = Candidate(group, [{place: episode.get("name") for place, episode in known.items()} for known in listings])
        seasons = [season for season in seasons if candidate.is_unsure_of(season)]
    return candidate, {place: episode.get("runtime") or 0 for listing in listings for place, episode in listing.items()}
