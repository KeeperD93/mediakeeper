"""Which title of today an old id was: the name to find it, then proof that it is the same work.

Rewriting the history of one title onto another of the same name is worse than leaving it:
``title_evidence`` says what proves two titles are one. Everything the history kept of an id is
compared, and the id moves only if all of it agrees; what is not certain stays as it is and is
reported.
"""
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from constants.stats_repair import (
    EPISODE_NOT_FOUND,
    LOOKUP_FAILED,
    MOVIE_NOT_FOUND,
    NOTHING_TO_MATCH_ON,
    SERIES_NOT_FOUND,
    TITLE_UNCERTAIN,
)
from services.stats_aggregator.recreated._lookup import (
    Episodes,
    Found,
    _episode_ids,
    _search,
)
from services.title_evidence import (
    Clues,
    SeriesProof,
    compare_series,
    plain,
    same_film,
)

logger = logging.getLogger("mediakeeper.stats.aggregator")


@dataclass
class Pairing:
    pairs: dict[str, str] = field(default_factory=dict)
    skipped: list[dict] = field(default_factory=list)
    details: list[dict] = field(default_factory=list)
    # ``{old series name: id}`` of the series proved to be the same.
    series: dict[str, str] = field(default_factory=dict)
    # ``{id: {(old series id, plain name)}}``: what one of them is proved to have been played as.
    known_as: dict[str, set[tuple[str, str]]] = field(default_factory=dict)


@dataclass(frozen=True)
class _Past:
    """An id the server dropped, with every row the history holds under it."""

    item_id: str
    rows: list

    def values(self, name: str) -> set:
        return {getattr(row, name) for row in self.rows}

    @property
    def title(self) -> str | None:
        return self.rows[-1].series_name or self.rows[-1].item_name

    @property
    def doubt(self) -> str:
        """Why the id cannot even be searched for, or ``""``."""
        if not self.values("item_type") <= {"Movie", "Episode"}:
            return NOTHING_TO_MATCH_ON
        # An id given to another title since, by a server installed again.
        if len({(row.item_type, plain(row.series_name)) for row in self.rows}) > 1:
            return TITLE_UNCERTAIN
        return "" if all(self.values("series_name" if self.is_episode else "item_name")) else NOTHING_TO_MATCH_ON

    @property
    def is_episode(self) -> bool:
        return self.rows[0].item_type == "Episode"

    @property
    def numbers(self) -> set[tuple[int | None, int | None]]:
        return {(row.season_number, row.episode_number) for row in self.rows}


def _clues(rows: list) -> Clues:
    return Clues.of(
        (row.item_name for row in rows), (row.runtime_ticks for row in rows), (row.file_name for row in rows),
    )


class _Server:
    """The media server, asked once about a title, a failure included: ``None``."""

    def __init__(self, client, url: str, api_key: str) -> None:
        self._access = (client, url, api_key)
        self._answers: dict = {}

    async def _once(self, ask: Callable[..., Awaitable], *question):
        key = (ask, *question)
        if key not in self._answers:
            try:
                self._answers[key] = await ask(*self._access, *question)
            except Exception as exc:  # noqa: BLE001 -- best-effort per title, keep pairing the rest
                logger.warning("[RECREATED] lookup failed for %s: %s", question[0], exc)
                self._answers[key] = None
        return self._answers[key]

    async def titles(self, name: str, item_type: str) -> list[Found] | None:
        return await self._once(_search, name, item_type)

    async def episodes(self, series_id: str) -> Episodes | None:
        return await self._once(_episode_ids, series_id)


async def _judge_film(server: _Server, past: _Past) -> tuple[str | None, str]:
    """The id of the film, or why it is left aside."""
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
        if all(same_film(_clues(rows), film.clues, film.year) for rows in by_name.values())
    ]
    # Two copies of it, each listed on its own: the file says which was played.
    played = past.values("file_name")
    same = [film for film in same if not film.clues.files.isdisjoint(played)] or same
    if len(same) > 1:
        return None, MOVIE_NOT_FOUND
    return (same[0].id, "") if same else (None, TITLE_UNCERTAIN)


def _by_item(rows: list) -> list[_Past]:
    rows_of = defaultdict(list)
    for row in rows:
        rows_of[row.item_id].append(row)
    return [_Past(item_id, rows) for item_id, rows in rows_of.items()]


def _listed(episodes: Episodes, past: _Past) -> list[Found]:
    """The episodes listed under the file played, else under its number: every episode of an import can
    bear the id of the series, and several numbers are then no single one."""
    by_file = {episodes.by_file[name] for name in past.values("file_name") if name in episodes.by_file}
    if by_file or len(past.numbers) > 1:
        return list(by_file)
    return [episodes.by_number[number] for number in past.numbers if number in episodes.by_number]


def _compare(episodes: Episodes, pasts: list[_Past]) -> tuple[dict[str, list[Found]], SeriesProof]:
    """What is listed for each episode played, and whether the two series are one."""
    listed = {past.item_id: _listed(episodes, past) for past in pasts}
    return listed, compare_series([
        (_clues(past.rows), listed[past.item_id][0].clues) for past in pasts if len(listed[past.item_id]) == 1
    ])


async def _judge_series(server: _Server, pasts: list[_Past]) -> tuple[str | None, dict[str, tuple[str | None, str]]]:
    """The id of the series when it is the same, then the verdict on each of its episodes."""

    def all_left(reason: str) -> tuple[None, dict]:
        return None, {past.item_id: (None, reason) for past in pasts}

    series = await server.titles(pasts[0].rows[0].series_name, "Series")
    if series is None:
        return all_left(LOOKUP_FAILED)
    if len(series) != 1:
        return all_left(SERIES_NOT_FOUND)
    episodes = await server.episodes(series[0].id)
    if episodes is None:
        return all_left(LOOKUP_FAILED)

    listed, proof = _compare(episodes, pasts)
    verdicts = {}
    for past in pasts:
        found = listed[past.item_id]
        if not found:
            verdicts[past.item_id] = None, TITLE_UNCERTAIN if len(past.numbers) > 1 else EPISODE_NOT_FOUND
        elif len(found) == 1 and proof.covers(_clues(past.rows), found[0].clues):
            verdicts[past.item_id] = found[0].id, ""
        else:
            verdicts[past.item_id] = None, TITLE_UNCERTAIN
    return series[0].id if proof.same else None, verdicts


async def _known_as(server: _Server, orphans: list, series: dict[str, str]) -> dict[str, set[tuple[str, str]]]:
    """The names each series found again was played under: the server may have corrected it.

    The id they share is only where to look: a server installed again counts from one, and gives
    it to another series. Under each name, the episodes have to be those of the series found.
    """
    found_under: dict[str, set[str]] = defaultdict(set)
    names: dict[tuple[str, str], list] = defaultdict(list)
    for row in orphans:
        if row.series_id:
            names[row.series_id, plain(row.series_name)].append(row)
            if row.series_name in series:
                found_under[row.series_id].add(series[row.series_name])
    known_as: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for (old_id, name), rows in names.items():
        for new_id in found_under[old_id]:
            episodes = await server.episodes(new_id)
            if episodes and _compare(episodes, _by_item(rows))[1].same:
                known_as[new_id].add((old_id, name))
    return known_as


async def pair_orphans(client, url: str, api_key: str, orphans: list) -> Pairing:
    """Pair what is certain among the rows whose id the server no longer knows."""
    server = _Server(client, url, api_key)
    pasts = _by_item(orphans)

    result = Pairing()
    verdicts: dict[str, tuple[str | None, str]] = {}
    by_series = defaultdict(list)
    for past in pasts:
        if past.doubt:
            verdicts[past.item_id] = None, past.doubt
        elif past.is_episode:
            by_series[plain(past.rows[0].series_name)].append(past)
        else:
            verdicts[past.item_id] = await _judge_film(server, past)
    for group in by_series.values():
        series_id, judged = await _judge_series(server, group)
        verdicts.update(judged)
        if series_id:
            result.series.update({name: series_id for past in group for name in past.values("series_name")})
    result.known_as = await _known_as(server, orphans, result.series)

    for past in pasts:
        new_id, reason = verdicts[past.item_id]
        entry = {"item_id": past.item_id, "title": past.title}
        if new_id:
            result.pairs[past.item_id] = new_id
            result.details.append({**entry, "new_item_id": new_id})
        else:
            result.skipped.append({**entry, "reason": reason})
    return result
