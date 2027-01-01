"""Which title of today an old id was: the name to find it, then proof that it is the same work.

Rewriting the history of one title onto another of the same name is worse than leaving it:
``title_evidence`` says what proves two titles are one. Everything the history kept of an id is
compared, and the id moves only if all of it agrees; what is not certain stays as it is and is
reported.
"""
from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace

from constants.stats_repair import (
    BY_FILES,
    BY_NAME,
    BY_TITLES,
    EPISODE_NOT_FOUND,
    LOOKUP_FAILED,
    MOVIE_NOT_FOUND,
    SERIES_NOT_FOUND,
    SEVERAL_MOVIES,
    SEVERAL_SERIES,
    TITLE_UNCERTAIN,
)
from services.stats_aggregator.libraries._listing import series_key
from services.stats_aggregator.recreated._known import Known
from services.stats_aggregator.recreated._library import Library, pairs_of
from services.stats_aggregator.recreated._lookup import Episodes, Found, Server
from services.stats_aggregator.recreated._played import (
    Group,
    Past,
    by_item,
    clues_of,
    group_by_series,
)
from services.stats_aggregator.recreated._series import SeriesFound
from services.title_evidence import (
    SeriesProof,
    are_same_files,
    compare_series,
    plain,
    same_film,
)

# The id of a title today, or why it is left aside.
type Verdict = tuple[str | None, str]


@dataclass
class Pairing:
    pairs: dict[str, str] = field(default_factory=dict)
    # What is paired with the name it has today, and what is left aside with the reason why.
    found: list[tuple[Past, str]] = field(default_factory=list)
    left: list[tuple[Past, str]] = field(default_factory=list)
    series: list[SeriesFound] = field(default_factory=list)


async def _judge_film(server: Server, library: Library, past: Past) -> tuple[Found | None, str]:
    """The film it is today, or why it is left aside."""
    found: dict[str, Found] = {}
    for name in past.values("item_name"):
        films = await server.titles(name, "Movie")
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
    if not same and library.is_at_rest:
        # Its name is in another language now: the original one is only where to look, the file itself has to be the same.
        same = [film for film in found.values() if film not in named and all(
            name == plain(film.original_name) and clues.measured & film.clues.measured for name, clues in played.items()
        )]
    # Two copies of it, each listed on its own: the file says which was played.
    files = past.values("file_name")
    same = [film for film in same if not film.clues.files.isdisjoint(files)] or same
    if len(same) == 1:
        return same[0], ""
    return None, SEVERAL_MOVIES if same else TITLE_UNCERTAIN if named else MOVIE_NOT_FOUND


def _listed(episodes: Episodes, past: Past) -> list[Found]:
    """The episodes listed under the file played, else under its number: every episode of an import can
    bear the id of the series, and several numbers are then no single one."""
    by_file = {episodes.by_file[name] for name in past.values("file_name") if name in episodes.by_file}
    if by_file or len(past.numbers) > 1:
        return list(by_file)
    return [episodes.by_number[number] for number in past.numbers if number in episodes.by_number]


def _compare(episodes: Episodes, pasts: Collection[Past]) -> tuple[dict[str, list[Found]], SeriesProof]:
    """What is listed for each episode played, and whether the two series are one."""
    listed = {past.item_id: _listed(episodes, past) for past in pasts}
    return listed, compare_series([
        (past.clues, listed[past.item_id][0].clues) for past in pasts if len(listed[past.item_id]) == 1
    ])


def _verdicts(pasts: Collection[Past], listed: Mapping[str, list[Found]], proof: SeriesProof) -> dict[str, Verdict]:
    verdicts: dict[str, Verdict] = {}
    for past in pasts:
        found = listed[past.item_id]
        if len(found) == 1 and proof.covers(past.clues, found[0].clues):
            verdicts[past.item_id] = found[0].id, ""
        else:
            verdicts[past.item_id] = None, TITLE_UNCERTAIN if found or len(past.numbers) > 1 else EPISODE_NOT_FOUND
    return verdicts


def _elsewhere(
    known: Known, library: Library, group: Group, named: Collection[Found], akin: Collection[str],
) -> tuple[str, str] | None:
    """The only series it can be when its name is not enough to tell, and what says so: judged on what the libraries
    hold, for the server not to be asked about a series that is left aside in the end."""
    namesakes = dict.fromkeys(library.named.get(group.key, ())) | {one.id: one.tmdb_id for one in named}
    if holders := library.with_the_files_of(group, akin):
        # Two copies: the one played is known by its id, or not at all.
        holders = holders if len(holders) == 1 else [series_id for series_id in holders if series_id == group.series_id]
        # Under another name, those that bear the one played have to have said no: one may only miss its episodes.
        is_free = all(library.can_tell(group, one) or known.is_another(group, one, number) for one, number in namesakes.items())
        return (holders[0], BY_FILES) if holders and (is_free or holders[0] in namesakes) else None
    if len(named) < 2:
        return None
    # Between namesakes, titles prove one only if they deny every other: a remake can share them.
    proofs = {series_id: compare_series(library.held_by(group, series_id)) for series_id in namesakes}
    others = {series_id for series_id, proof in proofs.items() if _is_another(proof, known, group, series_id, namesakes[series_id])}
    proved = [series_id for series_id, proof in proofs.items() if proof.same and series_id not in others]
    denied = {series_id for series_id, proof in proofs.items() if proof.same is False}
    # Installed again, the server can have given the id played to one of them: what it says denies nobody then.
    if group.series_id not in namesakes:
        denied |= others
    return (proved[0], BY_TITLES) if len(proved) == 1 and len(denied) == len(namesakes) - 1 else None


def _is_another(proof: SeriesProof, known: Known, group: Group, series_id: str, tmdb_id: int | None) -> bool:
    """Titles do not stand against what is known of the two series. The files do."""
    return proof.by_titles_alone and known.is_another(group, series_id, tmdb_id)


async def _judge_series(
    server: Server, known: Known, library: Library, group: Group,
) -> tuple[SeriesFound | None, dict[str, Verdict]]:
    """The series when it is the same, then the verdict on each of its episodes."""
    found = await server.titles(group.name, "Series")
    if found is None:
        return None, _all_left(group, LOOKUP_FAILED)
    # ``Test Series`` and ``Test-Series`` are one: the hyphen arrives with the server's own identification, not
    # with the folder. Several is a doubt: none is better placed than the others by its name alone.
    named = [one for one in found if series_key(one.name) == group.key]
    left = _all_left(group, SEVERAL_SERIES if named else SERIES_NOT_FOUND)
    if len(named) == 1:
        [one] = named
        episodes = await server.episodes(one.id)
        if episodes is None:
            return None, _all_left(group, LOOKUP_FAILED)
        listed, proof = _compare(episodes, group.pasts)
        if _is_another(proof, known, group, one.id, one.tmdb_id):
            proof = replace(proof, same=False)
        left = _verdicts(group.pasts, listed, proof)
        if proof.same:
            return SeriesFound(one.id, one.name, group, episodes.ids, _back(left), BY_NAME), left

    akin = {one.id for one in found}
    if not (only := _elsewhere(known, library, group, named, akin)):
        return None, left
    series_id, by = only
    series, verdicts = await _confirm(server, group, series_id, by, series_id in akin, any(one.id != series_id for one in named))
    return series, verdicts or left


async def _confirm(
    server: Server, group: Group, series_id: str, by: str, is_akin: bool, has_a_namesake: bool,
) -> tuple[SeriesFound | None, dict[str, Verdict]]:
    """The server has the last word: the libraries were read a moment ago, an hour at most. No verdict when it says no."""
    episodes, name = await server.episodes(series_id), await server.name_of(series_id)
    if episodes is None or not name:
        return None, _all_left(group, LOOKUP_FAILED)
    listed, proof = _compare(episodes, group.pasts)
    # Another series may be close, that lasts about the same: its episodes are told to the tick, no longer to the second.
    if by == BY_FILES:
        same = are_same_files(pairs_of(group, episodes), group.played, is_akin=is_akin)
        proof = SeriesProof(same, by_files=True, within=0, has_a_namesake=has_a_namesake)
    else:
        proof = replace(proof, within=0)
    verdicts = _verdicts(group.pasts, listed, proof)
    back = _back(verdicts)
    return (SeriesFound(series_id, name, group, episodes.ids, back, by), verdicts) if back else (None, {})


def _all_left(group: Group, reason: str) -> dict[str, Verdict]:
    return {past.item_id: (None, reason) for past in group.pasts}


def _back(verdicts: Mapping[str, Verdict]) -> set[str]:
    return {item_id for item_id, (new_id, _) in verdicts.items() if new_id}


async def _known_as(server: Server, orphans: list, series: SeriesFound) -> set[tuple[str, str | None]]:
    """The other names the series found again was played under: the server may have corrected it.

    The id they share is only where to look: a server installed again counts from one, and gives
    it to another series. Under each name, the episodes have to be those of the series found.
    """
    names = defaultdict(list)
    for row in orphans:
        if row.series_id in series.group.ids and (key := series_key(row.series_name)) != series.group.key:
            names[row.series_id, key].append(row)
    episodes = await server.episodes(series.id) if names else None
    return {name for name, rows in names.items() if episodes and _compare(episodes, by_item(rows))[1].same}


async def pair_orphans(server: Server, known: Known, library: Library, history: list[Past], orphans: list[Past]) -> Pairing:
    """Pair what is certain among the ids the server no longer knows. ``history``: those it knows as well."""
    result, episodes = Pairing(), []

    def settle(past: Past, new_id: str | None, said: str) -> None:
        if new_id:
            result.pairs[past.item_id] = new_id
        (result.found if new_id else result.left).append((past, said))

    for past in orphans:
        if past.is_episode and not past.doubt:
            episodes.append(past)
            continue
        film, reason = (None, past.doubt) if past.doubt else await _judge_film(server, library, past)
        settle(past, film and film.id, film.name if film else reason)
    rows = [row for past in orphans for row in past.rows]
    for group in group_by_series(episodes, history, known.still_there):
        series, verdicts = await _judge_series(server, known, library, group)
        if series:
            series.known_as = await _known_as(server, rows, series)
            result.series.append(series)
        for past in group.pasts:
            new_id, reason = verdicts[past.item_id]
            settle(past, new_id, series.name if series and new_id else reason)
    return result
