"""Which title of today an old id was: the name to find it, then proof that it is the same work.

Rewriting the history of one title onto another of the same name is worse than leaving it:
``title_evidence`` says what proves two titles are one. Everything the history kept of an id is
compared, and the id moves only if all of it agrees; what is not certain stays as it is and is
reported.
"""
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field, replace

from constants.stats_repair import (
    EPISODE_NOT_FOUND,
    LOOKUP_FAILED,
    MOVIE_NOT_FOUND,
    SERIES_NOT_FOUND,
    TITLE_UNCERTAIN,
)
from services.stats_aggregator.libraries._listing import series_key
from services.stats_aggregator.recreated._known import Known
from services.stats_aggregator.recreated._lookup import Episodes, Found, Server
from services.stats_aggregator.recreated._played import (
    Group,
    Past,
    by_item,
    clues_of,
    group_by_series,
)
from services.stats_aggregator.recreated._series import SeriesFound
from services.title_evidence import SeriesProof, compare_series, plain, same_film

# The id of a title today, or why it is left aside.
type Verdict = tuple[str | None, str]


@dataclass
class Pairing:
    pairs: dict[str, str] = field(default_factory=dict)
    skipped: list[dict] = field(default_factory=list)
    details: list[dict] = field(default_factory=list)
    series: list[SeriesFound] = field(default_factory=list)


async def _judge_film(server: Server, past: Past) -> Verdict:
    found = {}
    for name in past.values("item_name"):
        films = await server.titles(name, "Movie")
        if films is None:
            return None, LOOKUP_FAILED
        found.update({film.id: film for film in films})
    if not found:
        return None, MOVIE_NOT_FOUND
    # A film renamed keeps its id, but so does another film on a server installed again: what
    # was played under each name has to be this one.
    by_name = defaultdict(list)
    for row in past.rows:
        by_name[plain(row.item_name)].append(row)
    same = [
        film for film in found.values()
        if all(same_film(clues_of(rows), film.clues, film.year) for rows in by_name.values())
    ]
    # Two copies of it, each listed on its own: the file says which was played.
    played = past.values("file_name")
    same = [film for film in same if not film.clues.files.isdisjoint(played)] or same
    if len(same) > 1:
        return None, MOVIE_NOT_FOUND
    return (same[0].id, "") if same else (None, TITLE_UNCERTAIN)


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
        (clues_of(past.rows), listed[past.item_id][0].clues) for past in pasts if len(listed[past.item_id]) == 1
    ])


async def _judge_series(server: Server, known: Known, group: Group) -> tuple[SeriesFound | None, dict[str, Verdict]]:
    """The series when it is the same, then the verdict on each of its episodes."""

    def all_left(reason: str) -> tuple[None, dict]:
        return None, {past.item_id: (None, reason) for past in group.pasts}

    series = await server.titles(group.name, "Series")
    if series is None:
        return all_left(LOOKUP_FAILED)
    if len(series) != 1:
        return all_left(SERIES_NOT_FOUND)
    [one] = series
    episodes = await server.episodes(one.id)
    if episodes is None:
        return all_left(LOOKUP_FAILED)

    listed, proof = _compare(episodes, group.pasts)
    if proof.by_titles_alone and known.is_another(group, one):
        proof = replace(proof, same=False)
    verdicts: dict[str, Verdict] = {}
    for past in group.pasts:
        found = listed[past.item_id]
        if len(found) == 1 and proof.covers(clues_of(past.rows), found[0].clues):
            verdicts[past.item_id] = found[0].id, ""
        else:
            verdicts[past.item_id] = None, TITLE_UNCERTAIN if found or len(past.numbers) > 1 else EPISODE_NOT_FOUND
    if not proof.same:
        return None, verdicts
    back = {item_id for item_id, (new_id, _) in verdicts.items() if new_id}
    return SeriesFound(one.id, one.name, group, episodes.ids, back), verdicts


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


async def pair_orphans(server: Server, known: Known, history: list[Past], orphans: list[Past]) -> Pairing:
    """Pair what is certain among the ids the server no longer knows. ``history``: those it knows as well."""
    result = Pairing()
    verdicts: dict[str, Verdict] = {}
    episodes = []
    for past in orphans:
        if past.doubt:
            verdicts[past.item_id] = None, past.doubt
        elif past.is_episode:
            episodes.append(past)
        else:
            verdicts[past.item_id] = await _judge_film(server, past)
    rows = [row for past in orphans for row in past.rows]
    for group in group_by_series(episodes, history):
        series, judged = await _judge_series(server, known, group)
        verdicts |= judged
        if series:
            series.known_as = await _known_as(server, rows, series)
            result.series.append(series)

    for past in orphans:
        new_id, reason = verdicts[past.item_id]
        entry = {"item_id": past.item_id, "title": past.title}
        if new_id:
            result.pairs[past.item_id] = new_id
            result.details.append({**entry, "new_item_id": new_id})
        else:
            result.skipped.append({**entry, "reason": reason})
    return result
