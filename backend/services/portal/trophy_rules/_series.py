"""Trophies about whole seasons, whole series and whole libraries, title by title.

A library that is filling up, a disk that is off, a series that goes on: what is held then passes for
all there is, and a trophy given stays given. A rule that cannot tell answers ``None``.
"""
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime, timedelta

from sqlalchemy import Row

from constants.libraries import MOST_EPISODES_IN_A_FILE
from core.datetimes import to_utc
from services.title_evidence import plain

from ._finished import Finished, key_of_number, still_finished, with_others
from ._play import EPISODE, MOVIE, FinishedPlay, Play
from ._player import Need, Player, Rule
from ._progress import Progress
from ._works import SETTLING, Work, are_known

_MIN_EPISODES = 3
_BINGE_WINDOW = timedelta(hours=24)
_MIN_FILMS, _MIN_LIBRARY_EPISODES = 100, 1000
# How much of a work names its series, its season, and its place there.
_SERIES, _SEASON, _PLACE = 2, 3, 4


def seasons_in_a_day(player: Player) -> list[Finished]:
    """Seasons held from the first episode on, none missing, and watched whole within a day. What nobody
    numbered is asked for as well, and makes no season: it can be a bonus."""
    in_a_season = [title for title in player.inventory.titles if title.item_type == EPISODE and title.season_number is not None]
    held = [
        _finished(player, season, season[0].season_number, plays) for works, season in _watched_whole(player, in_a_season, _SEASON)
        if _is_unbroken(season) and (plays := _within_a_day([player.proofs.seen[work] for work in works]))
    ]
    return with_others(held, (
        Finished.of(key_of_number(number), season, plays) for number, seasons in _gone(player) for season, episodes in seasons.items()
        if len(episodes) >= _MIN_EPISODES and all(episodes) and (plays := _within_a_day(episodes))
    ))


def whole_series(player: Player) -> list[Finished]:
    """Series watched whole, specials aside."""
    held = [
        _finished(player, series, 0, [player.proofs.seen[work][0] for work in works])
        for works, series in _watched_whole(player, player.inventory.titles, _SERIES)
    ]
    gone = [
        (number, [plays for season in seasons.values() for plays in season]) for number, seasons in _gone(player)
        if all(seasons.values())
    ]
    return with_others(held, (
        Finished.of(key_of_number(number), 0, [plays[0] for plays in episodes]) for number, episodes in gone
        if len(episodes) >= _MIN_EPISODES and all(episodes)
    ))


def _gone(player: Player) -> Iterator[tuple[int, dict[int, list[list[FinishedPlay]]]]]:
    """The series no library holds any more, by TMDB number: the plays that finished each episode TMDB lists, by
    season, none at all for a season nobody can have finished. One that was played beyond that list is left out:
    the library numbered it otherwise, or took it for another."""
    outlines = player.inventory.outlines
    beyond = {
        number for number, season, episode, _ in _plays_of_the_gone(player, player.plays)
        if season not in outlines[number] or episode not in (outlines[number][season] or [episode])
    }
    seen: dict[int, dict[tuple[int, int], list[FinishedPlay]]] = defaultdict(lambda: defaultdict(list))
    for number, season, episode, play in _plays_of_the_gone(player, player.finished):
        seen[number][season, episode].append(play)
    for number, plays in seen.items():
        if number not in beyond:
            yield number, {
                season: [plays[season, episode] for episode in episodes or ()] for season, episodes in outlines[number].items()
            }


def _plays_of_the_gone[P: Play](player: Player, plays: Iterable[P]) -> Iterator[tuple[int, int, int, P]]:
    """Each with the number of its series, its season and its place there, specials aside."""
    for play in plays if player.inventory.outlines else ():
        number, season, episode = player.series_number(play), play.season_number, play.episode_number
        if number in player.inventory.outlines and number and season and episode is not None:
            yield number, season, episode, play


def _finished(player: Player, on_shelf: list[Row], season: int, plays: Iterable[FinishedPlay]) -> Finished:
    return Finished.of(player.proofs.works.key_of(on_shelf[0]), season, plays, {title.series_key for title in on_shelf})


def _count(found: Callable[[Player], list[Finished]], *, seasons: bool) -> Callable[[Player], Progress | None]:
    """Those found today, then those kept since the libraries let go of them, as long as all their plays count.
    No date: nothing says what the libraries held on a day gone by."""
    def judge(player: Player) -> Progress | None:
        if _cannot_tell(player):
            return None
        kept = still_finished((one for one in player.inventory.kept if bool(one.season_number) is seasons), player.finished)
        return Progress((None,) * len(with_others(found(player), kept)))
    return judge


def _cannot_tell(player: Player) -> bool:
    libraries = player.inventory.libraries
    if not player.inventory.has_aged or player.inventory.awaited is None:
        return True
    if not are_known(libraries):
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
    """A year in the name of a file, read as its last episode, fills no gap."""
    numbered = sorted({
        (title.episode_number, title.last_episode_number or 0) for title in season if title.episode_number is not None
    })
    reached = 0
    for first, last in numbered:
        if first > reached + 1:
            return False
        reached = max(reached, last if first < last < first + MOST_EPISODES_IN_A_FILE else first)
    return len({first for first, _ in numbered}) >= _MIN_EPISODES


def _within_a_day(episodes: list[list[FinishedPlay]]) -> list[FinishedPlay]:
    """A play of each, in any order, from the start of the first to the end of the last. None when there are not."""
    def until(end: datetime, plays: list[FinishedPlay]) -> Iterator[FinishedPlay]:
        return (play for play in plays if play.started_at and play.completed_at <= end and end - play.started_at <= _BINGE_WINDOW)

    for end in sorted({play.completed_at for plays in episodes for play in plays}):
        if all(any(True for _ in until(end, plays)) for plays in episodes):
            return [next(until(end, plays)) for plays in episodes]
    return []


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


_WITH_INVENTORY = frozenset({Need.PLAYS, Need.TITLES, Need.INVENTORY})
# Rule -> what it finds today, that ``finished_series`` keeps.
FINISHED = {"season_binge": seasons_in_a_day, "series_completed": whole_series}
RULES = {
    "season_binge": Rule(_count(seasons_in_a_day, seasons=True), _WITH_INVENTORY, title_field="tmdb_id"),
    "series_completed": Rule(_count(whole_series, seasons=False), _WITH_INVENTORY, title_field="tmdb_id"),
    "secret_total": Rule(whole_library, _WITH_INVENTORY | {Need.WHOLE_LIBRARIES}, title_field="tmdb_id"),
}
