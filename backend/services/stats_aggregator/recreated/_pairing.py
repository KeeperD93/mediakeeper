"""Which title of today an old id was: the name to find it, and one clue more to believe it.

Two titles can bear one name, a remake and the film it replaced, and rewriting the history
of one onto the other cannot be undone. The name of the played file is that clue, or else
the runtime; a file that names another year, or a runtime that differs, speaks against it.
Without a clue, or with two that disagree, the history stays as it is and the title is
reported.
"""
import logging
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
from services.title_evidence import other_year, same_cut

logger = logging.getLogger("mediakeeper.stats.aggregator")


@dataclass(frozen=True)
class _Verdict:
    new_id: str | None = None
    reason: str = ""
    # Paired on its number and its runtime, not on its file: believed as long as no other
    # episode of the series disagrees.
    by_number: bool = False
    disagrees: bool = False


@dataclass
class Pairing:
    pairs: dict[str, str] = field(default_factory=dict)
    skipped: list[dict] = field(default_factory=list)
    details: list[dict] = field(default_factory=list)
    # ``{old series name: id}`` of the series nothing speaks against.
    series: dict[str, str] = field(default_factory=dict)


class _Server:
    """The media server, asked once about a title however many rows it has."""

    def __init__(self, client, url: str, api_key: str) -> None:
        self._access = (client, url, api_key)
        self._series: dict[str, list[Found]] = {}
        self._episodes: dict[str, Episodes] = {}
        self._movies: dict[str, list[Found]] = {}

    async def series(self, name: str) -> list[Found]:
        if name not in self._series:
            self._series[name] = await _search(*self._access, name, "Series")
        return self._series[name]

    async def movies(self, name: str) -> list[Found]:
        if name not in self._movies:
            self._movies[name] = await _search(*self._access, name, "Movie")
        return self._movies[name]

    async def episodes(self, series_id: str) -> Episodes:
        if series_id not in self._episodes:
            self._episodes[series_id] = await _episode_ids(*self._access, series_id)
        return self._episodes[series_id]


def _runtime_differs(row, found: Found) -> bool:
    return bool(row.runtime_ticks and found.runtime_ticks) and not same_cut(row.runtime_ticks, [found.runtime_ticks])


def _year_differs(row, found: Found) -> bool:
    return other_year(row.file_name, [found.year] if found.year else [])


async def _judge_episode(server: _Server, row) -> _Verdict:
    series = await server.series(row.series_name)
    if len(series) != 1:
        return _Verdict(reason=SERIES_NOT_FOUND)
    episodes = await server.episodes(series[0].id)
    by_file = episodes.by_file.get(row.file_name)
    found = by_file or episodes.by_number.get((row.season_number, row.episode_number))
    if not found:
        return _Verdict(reason=EPISODE_NOT_FOUND)
    # A bare « S01E01.mkv » is the name of many files.
    if _runtime_differs(row, found) or (not by_file and _year_differs(row, series[0])):
        return _Verdict(reason=TITLE_UNCERTAIN, disagrees=True)
    if by_file:
        return _Verdict(found.id)
    if row.runtime_ticks and found.runtime_ticks:
        return _Verdict(found.id, by_number=True)
    return _Verdict(reason=TITLE_UNCERTAIN)


async def _judge_movie(server: _Server, row) -> _Verdict:
    movies = await server.movies(row.item_name)
    by_file = [found for found in movies if found.file_name and found.file_name == row.file_name]
    if len(by_file) == 1 and not _runtime_differs(row, by_file[0]):
        return _Verdict(by_file[0].id)
    if len(movies) != 1:
        return _Verdict(reason=MOVIE_NOT_FOUND)
    found = movies[0]
    if same_cut(row.runtime_ticks, [found.runtime_ticks]) and not _year_differs(row, found):
        return _Verdict(found.id)
    return _Verdict(reason=TITLE_UNCERTAIN)


async def _judge(server: _Server, row) -> _Verdict:
    if row.item_type == "Episode" and row.series_name:
        return await _judge_episode(server, row)
    if row.item_type == "Movie" and row.item_name:
        return await _judge_movie(server, row)
    return _Verdict(reason=NOTHING_TO_MATCH_ON)


async def pair_orphans(client, url: str, api_key: str, orphans: list) -> Pairing:
    """Pair what is certain among the rows whose id the server no longer knows."""
    server = _Server(client, url, api_key)
    judged = []
    for row in orphans:
        try:
            verdict = await _judge(server, row)
        except Exception as exc:  # noqa: BLE001 -- best-effort per row, keep pairing the rest
            logger.warning("[RECREATED] lookup failed for %s: %s", row.item_id, exc)
            verdict = _Verdict(reason=LOOKUP_FAILED)
        judged.append((row, verdict))

    # One runtime can agree by chance: with another that does not, two series share the name.
    doubted = {row.series_name for row, verdict in judged if verdict.disagrees}
    result = Pairing()
    for row, verdict in judged:
        title = row.series_name or row.item_name
        if verdict.by_number and row.series_name in doubted:
            verdict = _Verdict(reason=TITLE_UNCERTAIN)
        if not verdict.new_id:
            result.skipped.append({"item_id": row.item_id, "title": title, "reason": verdict.reason})
            continue
        result.pairs[row.item_id] = verdict.new_id
        result.details.append({"item_id": row.item_id, "new_item_id": verdict.new_id, "title": title})
        if row.series_name and row.series_name not in doubted:
            result.series[row.series_name] = (await server.series(row.series_name))[0].id
    return result
