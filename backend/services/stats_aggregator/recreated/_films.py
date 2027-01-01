"""Which film of today an old id was."""
from collections import defaultdict
from collections.abc import Collection

from sqlalchemy.ext.asyncio import AsyncSession

from constants.stats_repair import (
    LOOKUP_FAILED,
    MOVIE_NOT_FOUND,
    ONLY_A_COPY,
    SEVERAL_MOVIES,
    TITLE_UNCERTAIN,
)
from core.database import release_connection
from services.stats_aggregator.recreated._library import Films, films_as_long
from services.stats_aggregator.recreated._lookup import MOVIE, Found, Server
from services.stats_aggregator.recreated._played import Past, clues_of
from services.title_evidence import plain, same_film


async def judge_films(db: AsyncSession, server: Server, films: Collection[Past]) -> dict[str, tuple[Found | None, str]]:
    """The film each of them is today, or why it is left aside."""
    judged = {past.item_id: await _judge(server, past) for past in films}
    if missing := [past for past in films if judged[past.item_id][1] in (MOVIE_NOT_FOUND, TITLE_UNCERTAIN)]:
        as_long = await films_as_long(db, missing)
        await release_connection(db)
        judged |= {past.item_id: await _judge(server, past, as_long) for past in missing}
    return judged


async def _judge(server: Server, past: Past, as_long: Films | None = None) -> tuple[Found | None, str]:
    """``as_long``: the films whose file lasts, to the tick, what one of those played did, once its name was not enough."""
    found: dict[str, Found] = {}
    for name in past.values("item_name"):
        films = await server.titles(name, MOVIE)
        if films is None:
            return None, LOOKUP_FAILED
        found |= {film.id: film for film in films}
    # A film renamed keeps its id, but so does another film on a server installed again: what
    # was played under each name has to be this one.
    rows_of = defaultdict(list)
    for row in past.rows:
        rows_of[plain(row.item_name)].append(row)
    played = {name: clues_of(rows) for name, rows in rows_of.items()}

    named = [film for film in found.values() if plain(film.name) in played]
    same = [film for film in named if all(same_film(clues, film.clues, film.year) for clues in played.values())]
    if not same and as_long:
        # Its name can be in another language now: the original one is only where to look, the file itself has to be the same.
        holders = [film for film in found.values() if film not in named and all(
            name == plain(film.original_name) and clues.measured & film.clues.measured for name, clues in played.items()
        )]
        same = [film for film in holders if not as_long.is_copy(past, film.id)]
        if holders and not same:
            return None, ONLY_A_COPY
        # One whose library is still read can be the right one as well: nothing is said before.
        if any(film.id not in as_long.settled for film in same):
            same = []
    # Two copies of it, each listed on its own: the file says which was played.
    files = past.values("file_name")
    same = [film for film in same if not film.clues.files.isdisjoint(files)] or same
    if len(same) == 1:
        return same[0], ""
    return None, SEVERAL_MOVIES if same else TITLE_UNCERTAIN if named else MOVIE_NOT_FOUND
