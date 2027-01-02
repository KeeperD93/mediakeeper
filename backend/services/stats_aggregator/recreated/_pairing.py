"""Which title of today an old id was: the name to find it, then proof that it is the same work.

Rewriting the history of one title onto another of the same name is worse than leaving it:
``title_evidence`` says what proves two titles are one. Everything the history kept of an id is
compared, and the id moves only if all of it agrees; what is not certain stays as it is and is
reported.

Most are found by their name. What the libraries hold is read for the others alone, a few at a time:
after a folder that holds them all was renamed, it would be the whole of it.
"""
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Set
from dataclasses import dataclass, field, replace
from itertools import batched

from sqlalchemy.ext.asyncio import AsyncSession

from constants.stats_repair import (
    BY_FILES,
    BY_NAME,
    EPISODE_NOT_FOUND,
    LOOKUP_FAILED,
    ONLY_A_COPY,
    SERIES_NOT_FOUND,
    SEVERAL_SERIES,
    TITLE_UNCERTAIN,
)
from core.database import release_connection
from services.stats_aggregator.libraries._listing import series_key
from services.stats_aggregator.recreated._departures import Told
from services.stats_aggregator.recreated._films import judge_films
from services.stats_aggregator.recreated._known import Known
from services.stats_aggregator.recreated._library import Library, pairs_of, read_library
from services.stats_aggregator.recreated._lookup import (
    SERIES,
    Episodes,
    Found,
    Server,
)
from services.stats_aggregator.recreated._played import (
    Group,
    Past,
    by_item,
    group_by_series,
    ids_by_name,
)
from services.stats_aggregator.recreated._series import SeriesFound
from services.title_evidence import (
    SeriesProof,
    are_same_files,
    compare_series,
    same_episode,
)

# The id of a title today, or why it is left aside.
type Verdict = tuple[str | None, str]
type Judged = tuple[SeriesFound | None, dict[str, Verdict]]

# How many series are judged on one reading of the libraries.
_AT_ONCE = 100


@dataclass
class Pairing:
    pairs: dict[str, str] = field(default_factory=dict)
    # What is paired with the name it has today, and what is left aside with the reason why.
    found: list[tuple[Past, str]] = field(default_factory=list)
    left: list[tuple[Past, str]] = field(default_factory=list)
    series: list[SeriesFound] = field(default_factory=list)

    def settle(self, past: Past, new_id: str | None, said: str) -> None:
        if new_id:
            self.pairs[past.item_id] = new_id
        (self.found if new_id else self.left).append((past, said))


@dataclass
class _Case:
    """A series played, and what was found of it."""

    group: Group
    series: SeriesFound | None
    verdicts: dict[str, Verdict]

    @property
    def is_open(self) -> bool:
        return not self.series and all(reason != LOOKUP_FAILED for _, reason in self.verdicts.values())


async def pair_orphans(db: AsyncSession, server: Server, known: Known, history: list[Past], orphans: list[Past]) -> Pairing:
    """Pair what is certain among the ids the server no longer knows. ``history``: those it knows as well."""
    result = Pairing()
    films, episodes = [], []
    for past in orphans:
        if past.doubt:
            result.settle(past, None, past.doubt)
        else:
            (episodes if past.is_episode else films).append(past)
    for past, (film, reason) in zip(films, (await judge_films(db, server, films)).values(), strict=True):
        result.settle(past, film and film.id, film.name if film else reason)
    await _pair_episodes(db, server, known, history, episodes, result)
    # Under any other name as well, those left aside included.
    rows_of = defaultdict(list)
    for past in orphans:
        for row in past.rows:
            rows_of[row.series_id].append(row)
    for one in result.series:
        one.known_as = await _known_as(server, rows_of, one)
    return result


async def _pair_episodes(
    db: AsyncSession, server: Server, known: Known, history: Collection[Past], episodes: Collection[Past], result: Pairing,
) -> None:
    ids = ids_by_name(history)
    cases = [_Case(group, *await _by_name(server, known, group)) for group in group_by_series(episodes, ids, known.still_there)]
    for some in batched([case for case in cases if case.is_open], _AT_ONCE, strict=False):
        library = await read_library(db, [past for case in some for past in case.group.pasts])
        await release_connection(db)
        for case in some:
            if judged := await _by_files(server, known, library, case.group):
                case.series, case.verdicts = judged
    found_as = _found_as(cases)
    for case in cases:
        found = found_as[case.group.key]
        if case.is_open and not case.group.series_id and (judged := await _with_the_others(server, known, case.group, found, ids)):
            case.series, case.verdicts = judged

    result.series = [case.series for case in cases if case.series]
    for one in result.series:
        one.is_alone = one.is_alone and _is_alone(one, found_as[one.group.key], known, ids)
    for case in cases:
        for past in case.group.pasts:
            new_id, reason = case.verdicts[past.item_id]
            result.settle(past, new_id, case.series.name if case.series and new_id else reason)


def _found_as(cases: Iterable[_Case]) -> Mapping[str | None, list[SeriesFound]]:
    """The series found again, by the name each was played under."""
    found_as = defaultdict(list)
    for case in cases:
        if case.series:
            found_as[case.group.key].append(case.series)
    return found_as


def _bearers(found: Collection[Found], group: Group) -> dict[str, Found]:
    """Those of the name played. ``Test Series`` and ``Test-Series`` are one: the hyphen arrives with the server's own
    identification, not with the folder."""
    return {one.id: one for one in found if series_key(one.name) == group.key}


async def _by_name(server: Server, known: Known, group: Group) -> Judged:
    """The only series of that name, when its episodes are those played, then the verdict on each of them."""
    found = await server.titles(group.name, SERIES)
    if found is None:
        return None, _all_left(group, LOOKUP_FAILED)
    named = _bearers(found, group)
    # Several is a doubt: none is better placed than the others by its name alone.
    if len(named) != 1:
        return None, _all_left(group, SEVERAL_SERIES if named else SERIES_NOT_FOUND)
    [one] = named.values()
    episodes = await server.episodes(one.id)
    if episodes is None:
        return None, _all_left(group, LOOKUP_FAILED)
    listed, proof = _compare(episodes, group.pasts)
    # Titles do not stand against what is known of the two series. The files do.
    if proof.by_titles_alone and known.is_another(group, one.id, one.tmdb_id):
        proof = replace(proof, same=False)
    verdicts = _verdicts(group.pasts, listed, proof)
    return _found(one.id, one.name, group, episodes, verdicts, BY_NAME) if proof.same else None, verdicts


async def _by_files(server: Server, known: Known, library: Library, group: Group) -> Judged | None:
    """The series that holds the files played, whatever its name. Judged on what the libraries hold, for the server not
    to be asked about a series that is left aside in the end; then it has the last word, as they were read a moment ago."""
    found = await server.titles(group.name, SERIES) or []
    akin, named = {one.id for one in found}, _bearers(found, group)
    holders, played_id = library.with_the_files_of(group, akin), group.series_id
    if played_id in holders:
        holders = [played_id]
    elif played_id and played_id in known.still_there and compare_series(library.held_by(group, played_id)).same is not False:
        # Deleted from a series that stays: another that holds them is a copy of it.
        return None
    else:
        told = {series_id: library.told_of(group, series_id) for series_id in holders}
        holders = [series_id for series_id in holders if told[series_id] is not Told.COPY]
        # One that may be the series itself: no other takes its place.
        if told and (not holders or Told.DOUBT in told.values()):
            return None, _all_left(group, ONLY_A_COPY)
        # Two copies, or one that is still read: nothing tells which was played. A library never read whole goes on
        # holding what the server forgot.
        if len(holders) != 1 or any([await server.name_of(series_id) != "" for series_id in library.on_their_way(group)]):
            return None
    [series_id] = holders
    namesakes = dict.fromkeys(library.named.get(group.key, set()) & library.series.keys()) | {one: bearer.tmdb_id for one, bearer in named.items()}
    # Under another name, those that bear the one played have to have said no: one may only miss its episodes.
    if series_id not in namesakes and not all(
        library.can_tell(group, one) or known.is_another(group, one, tmdb_id) for one, tmdb_id in namesakes.items()
    ):
        return None

    episodes, name = await server.episodes(series_id), await server.name_of(series_id)
    if episodes is None or not name:
        return None, _all_left(group, LOOKUP_FAILED)
    listed, _ = _compare(episodes, group.pasts)
    same = are_same_files(pairs_of(group, episodes), group.played, is_akin=series_id in akin)
    verdicts = _verdicts(group.pasts, listed, SeriesProof(same, by_files=True, to_the_tick=True))
    if not _back(verdicts):
        return None
    series = _found(series_id, name, group, episodes, verdicts, BY_FILES)
    series.is_alone = not (library.named.get(group.key, set()) | named.keys()) - {series_id, group.series_id}
    return series, verdicts


async def _with_the_others(
    server: Server, known: Known, group: Group, found: Collection[SeriesFound], ids: Mapping[str | None, Set[str]],
) -> Judged | None:
    """Plays that do not say their series, when every one the history knows of under that name is the same, ``found``
    again: they are compared along with its episodes, since a few without a title prove nothing alone."""
    same = [one for one in found if one.by == BY_NAME]
    named = _bearers(await server.titles(group.name, SERIES) or [], group)
    if not same or named.keys() != {one.id for one in same} or not ids[group.key] <= {one.group.series_id for one in same} | named.keys():
        return None
    [one] = named.values()
    episodes = await server.episodes(one.id)
    if episodes is None or known.is_another(group, one.id, one.tmdb_id):
        return None
    beside = [past for other in same for past in other.group.pasts if past.item_id in other.back]
    listed, proof = _compare(episodes, [*group.pasts, *beside])
    verdicts = _verdicts(group.pasts, listed, proof)
    return (_found(one.id, one.name, group, episodes, verdicts, BY_NAME), verdicts) if _back(verdicts) else None


def _is_alone(one: SeriesFound, found: Collection[SeriesFound], known: Known, ids: Mapping[str | None, Set[str]]) -> bool:
    """Whether neither the history nor TMDB tells of another series that bore the name it was played under. ``found``:
    those found again under that name."""
    its = {one.id, *(other.group.series_id for other in found if other.id == one.id)}
    return ids[one.group.key] <= its and known.is_one(one.group.key)


def _listed(episodes: Episodes, past: Past) -> list[Found]:
    """The episodes listed under the file played, else under its number."""
    by_file = {episodes.by_file[name] for name in past.values("file_name") if name in episodes.by_file}
    if by_file:
        return list(by_file)
    found = {episodes.by_number[number] for number in past.numbers if number in episodes.by_number}
    if len(past.numbers) == 1:
        return list(found)
    # Numbered again since, or every episode of an import under the id of the series: each of them has to be that one.
    return [one for one in found if all(same_episode(clues, one.clues) for clues in past.clues_at.values())]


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


def _found(series_id: str, name: str, group: Group, episodes: Episodes, verdicts: Mapping[str, Verdict], by: str) -> SeriesFound:
    numbers = {number for number, one in episodes.by_number.items() if one.is_there}
    return SeriesFound(series_id, name, group, episodes.ids, _back(verdicts), by, numbers)


def _all_left(group: Group, reason: str) -> dict[str, Verdict]:
    return {past.item_id: (None, reason) for past in group.pasts}


def _back(verdicts: Mapping[str, Verdict]) -> set[str]:
    return {item_id for item_id, (new_id, _) in verdicts.items() if new_id}


async def _known_as(server: Server, rows_of: Mapping[str | None, list], series: SeriesFound) -> set[tuple[str, str | None]]:
    """The other names the series found again was played under: the server may have corrected it. ``rows_of``: what the
    history holds of the orphans, by the id of their series.

    The id they share is only where to look: a server installed again counts from one, and gives
    it to another series. Under each name, the episodes have to be those of the series found.
    """
    names = defaultdict(list)
    for series_id in series.group.ids:
        for row in rows_of.get(series_id, ()):
            if (key := series_key(row.series_name)) != series.group.key:
                names[series_id, key].append(row)
    episodes = await server.episodes(series.id) if names else None
    return {name for name, rows in names.items() if episodes and _compare(episodes, by_item(rows))[1].same}
