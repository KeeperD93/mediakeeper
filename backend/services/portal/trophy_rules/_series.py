"""Trophies about whole seasons and whole series."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from ._player import Player, Rule
from ._progress import Progress, in_order, nth_times
from ._viewing import EPISODE

_BINGE_WINDOW = timedelta(hours=24)
_BINGE_MIN_EPISODES = 3
_SERIES_SEASONS = 3


def season_binges(player: Player) -> Progress:
    """Seasons whose first episodes, three at least and none missing, started within a day."""
    seasons: dict[tuple[str, int], list[tuple[datetime, int]]] = defaultdict(list)
    for play in player.dated:
        if (
            play.item_type == EPISODE and play.series_name
            and play.season_number is not None and play.episode_number is not None
        ):
            seasons[(play.series_name, play.season_number)].append((play.started_at, play.episode_number))
    return Progress(in_order(moment for episodes in seasons.values() for moment in _binge(episodes)))


def _binge(episodes: list[tuple[datetime, int]]) -> list[datetime]:
    """The moment the binge was complete, alone in its list."""
    window: Counter[int] = Counter()
    left = 0
    for started, number in episodes:
        window[number] += 1
        while started - episodes[left][0] > _BINGE_WINDOW:
            gone = episodes[left][1]
            window[gone] -= 1
            if not window[gone]:
                del window[gone]
            left += 1
        if len(window) >= _BINGE_MIN_EPISODES and min(window) == 1 and max(window) == len(window):
            return [started]
    return []


def completed_series(player: Player) -> Progress:
    """Series played in three different seasons."""
    seasons: dict[tuple[str, int], datetime | None] = {}
    for play in player.plays:
        if play.item_type == EPISODE and play.series_name is not None and play.season_number is not None:
            seasons.setdefault((play.series_name, play.season_number), play.started_at)
    return Progress(nth_times(((name, moment) for (name, _), moment in seasons.items()), _SERIES_SEASONS))


RULES = {
    "season_binge": Rule(season_binges),
    "series_completed": Rule(completed_series),
}
