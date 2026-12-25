"""Trophies about whole seasons, whole series and whole libraries, title by title.

A library that is filling up, a disk that is off, a series that goes on: what is held then passes for
all there is, and a trophy given stays given. A rule that cannot tell answers ``None``.
"""
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import timedelta

from sqlalchemy import Row

from core.datetimes import to_utc
from services.title_evidence import plain

from ._play import EPISODE, MOVIE, FinishedPlay
from ._player import Need, Player, Rule
from ._progress import Progress
from ._works import SETTLING, Work

_MIN_EPISODES = 3
_BINGE_WINDOW = timedelta(hours=24)
_MIN_FILMS, _MIN_LIBRARY_EPISODES = 100, 1000
# How much of a work names its series, its season, and its place there.
_SERIES, _SEASON, _PLACE = 2, 3, 4


def season_binges(player: Player) -> Progress | None:
    """Seasons held from the first episode on, none missing, and watched whole within a day. What nobody
    numbered is asked for as well, and makes no season: it can be a bonus."""
    in_a_season = [title for title in player.inventory.titles if title.item_type == EPISODE and title.season_number is not None]
    return _count(player, (
        _is_unbroken(season) and _within_a_day([player.proofs.seen[work] for work in works])
        for works, season in _watched_whole(player, in_a_season, _SEASON)
    ))


def completed_series(player: Player) -> Progress | None:
    """Series watched whole, specials aside."""
    return _count(player, (True for _ in _watched_whole(player, player.inventory.titles, _SERIES)))


def _count(player: Player, held: Iterable[bool]) -> Progress | None:
    """No date: nothing says what the libraries held on a day gone by."""
    return None if _cannot_tell(player) else Progress((None,) * sum(held))


def _cannot_tell(player: Player) -> bool:
    libraries = player.inventory.libraries
    if not player.inventory.has_aged or player.inventory.awaited is None:
        return True
    # What a library lacks until it is settled is written nowhere: it could be of any series.
    if not all(library.is_settled for library in libraries if library.may_hold_series):
        return True
    late = {library.lib_id for library in libraries if not library.is_fresh(player.now)}
    return any(title.library_id in late for title in player.inventory.titles)


def _watched_whole(player: Player, titles: Iterable[Row], part: int) -> Iterator[tuple[set[Work], list[Row]]]:
    """The series, or the seasons, whose every episode was watched and that nothing is coming to."""
    works, seen = player.proofs.works, player.proofs.seen
    groups: dict[Work, list[tuple[Work, Row]]] = defaultdict(list)
    for title in titles:
        if title.item_type == EPISODE and (work := works.of(title)):
            groups[(*works.series_of(title), title.season_number)[:part]].append((work, title))
    listed = {work for held in groups.values() for work, _ in held}
    news = {work[:part] for work in _watched_before_listed(player, listed)}
    for group, held in groups.items():
        episodes, on_shelf = {work for work, _ in held}, [title for _, title in held]
        if (
            len({work[:_PLACE] for work in episodes}) >= _MIN_EPISODES and episodes <= seen.keys() and works.is_certain(works.series_of(on_shelf[0]))
            and group not in news and not any(_is_moving(player, title) for title in on_shelf)
        ):
            yield episodes, on_shelf


def _watched_before_listed(player: Player, listed: set[Work]) -> list[Work]:
    """The episodes watched since the last reading that it did not show: they came after it, and may not
    have come alone."""
    readings = [library.listed_at for library in player.inventory.libraries if library.may_hold_series and library.listed_at]
    return [
        work for work, plays in player.proofs.seen.items()
        if work not in listed and readings and any(play.completed_at >= min(readings) for play in plays)
    ]


def _is_moving(player: Player, title: Row) -> bool:
    """Whether its season has an episode to come, or one that came out or arrived less than two weeks ago."""
    days = (to_utc(title.released_at), to_utc(title.arrived_at))
    _, number = player.proofs.works.series_of(title)  # A copy may have no number of its own.
    return (number, title.season_number) in (player.inventory.awaited or ()) or any(
        day and player.now - day < SETTLING for day in days
    )


def _is_unbroken(season: Iterable[Row]) -> bool:
    numbered = sorted({
        (title.episode_number, title.last_episode_number or 0) for title in season if title.episode_number is not None
    })
    reached = 0
    for first, last in numbered:
        if first > reached + 1:
            return False
        reached = max(reached, first, last)
    return len({first for first, _ in numbered}) >= _MIN_EPISODES


def _within_a_day(episodes: list[list[FinishedPlay]]) -> bool:
    """In any order, from the start of the first to the end of the last."""
    return any(
        all(any(
            play.started_at and play.completed_at <= end and end - play.started_at <= _BINGE_WINDOW for play in plays
        ) for plays in episodes)
        for end in {play.completed_at for plays in episodes for play in plays}
    )


def whole_library(player: Player) -> Progress | None:
    """A library, every title of it watched. Never nought: another could be, that cannot be judged today."""
    return Progress((None,)) if any(_is_seen_whole(player, library_id) for library_id in player.inventory.whole) else None


def _is_seen_whole(player: Player, library_id: str) -> bool:
    held = [
        (title, work) for title in player.inventory.titles
        if title.library_id == library_id and (work := player.proofs.works.of(title))
    ]
    # One gone for less than seven days is asked for, its disk may be off, but makes no library larger.
    here = [(title, work) for title, work in held if not title.missed_readings]
    episodes = {work for title, work in here if title.item_type == EPISODE}
    return (_films_at_least(here) >= _MIN_FILMS or len(episodes) >= _MIN_LIBRARY_EPISODES) and all(
        work in player.proofs.seen for _, work in held
    )


def _films_at_least(here: list[tuple[Row, Work]]) -> int:
    """Without a number, a second copy of a film cannot be told from another of its name: they count for one."""
    films = [(title, work) for title, work in here if title.item_type == MOVIE]
    named = {plain(title.name) for title, _ in films if title.tmdb_id}
    return len({work for title, work in films if title.tmdb_id}) + len({plain(title.name) for title, _ in films} - named)


_WITH_INVENTORY = frozenset({Need.PLAYS, Need.INVENTORY})
RULES = {
    "season_binge": Rule(season_binges, _WITH_INVENTORY),
    "series_completed": Rule(completed_series, _WITH_INVENTORY),
    "secret_total": Rule(whole_library, _WITH_INVENTORY | {Need.TITLES, Need.WHOLE_LIBRARIES}, title_field="tmdb_id"),
}
