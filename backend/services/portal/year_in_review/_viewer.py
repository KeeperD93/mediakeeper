"""What kind of viewer a year makes: one plain rule each, the first that holds."""
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Final

from constants.year_in_review import ViewerKind
from services.portal.profile_stats_playback import _HOUR_BUCKETS

from ._roots import Roots

# Under ten hours, one evening would decide.
_ENOUGH_MINUTES: Final[int] = 10 * 60
_LONG_DAYS: Final[int] = 5
_OLD_BEFORE: Final[int] = 2000
_LANGUAGES: Final[int] = 6
_WIDEST_GENRE: Final[int] = 20


@dataclass(frozen=True)
class Habits:
    """What the rules look at, all of it told elsewhere on the page."""

    minutes: int
    # In seconds: all that was watched, then each hour of the week, empty when most hours are not known.
    watched: int
    hours: Sequence[Sequence[int]]
    # Days of eight hours or more, as the Marathoner trophy counts them.
    long_days: int
    movie_minutes: int
    series_minutes: int
    roots: Roots
    # The share of each genre, in hundredths, the most watched first.
    genres: Sequence[int]


def viewer_kind(habits: Habits) -> ViewerKind:
    if habits.minutes < _ENOUGH_MINUTES:
        return ViewerKind.OWN_PACE
    return next((kind for kind, holds in _RULES if holds(habits)), ViewerKind.OWN_PACE)


def _at_least(part: int, whole: int, share: Fraction) -> bool:
    return whole > 0 and part >= whole * share


def _mostly_at(moment: str) -> Callable[[Habits], bool]:
    """A third of the time, at a moment of the day as the profile page cuts it. What was watched at an
    hour nobody knows is no proof of it."""
    def holds(habits: Habits) -> bool:
        then = sum(day[hour] for day in habits.hours for hour in _HOUR_BUCKETS[moment])
        return _at_least(then, habits.watched, Fraction(1, 3))
    return holds


def _old_titles(habits: Habits) -> bool:
    old = sum(count for decade, count in habits.roots.decades.items() if decade < _OLD_BEFORE)
    return _at_least(old, habits.roots.titles, Fraction(1, 3))


def _in_movies(habits: Habits) -> bool:
    return _at_least(habits.movie_minutes, habits.movie_minutes + habits.series_minutes, Fraction(2, 3))


def _in_series(habits: Habits) -> bool:
    return _at_least(habits.series_minutes, habits.movie_minutes + habits.series_minutes, Fraction(4, 5))


# What sets somebody apart the most comes first.
_RULES: tuple[tuple[ViewerKind, Callable[[Habits], bool]], ...] = (
    (ViewerKind.NIGHT_OWL, _mostly_at("night")),
    (ViewerKind.EARLY_BIRD, _mostly_at("morning")),
    (ViewerKind.MARATHONER, lambda habits: habits.long_days >= _LONG_DAYS),
    (ViewerKind.NOSTALGIC, _old_titles),
    (ViewerKind.GLOBETROTTER, lambda habits: len(habits.roots.languages) >= _LANGUAGES),
    (ViewerKind.MOVIE_LOVER, _in_movies),
    (ViewerKind.SERIES_FAN, _in_series),
    (ViewerKind.EXPLORER, lambda habits: bool(habits.genres) and habits.genres[0] <= _WIDEST_GENRE),
)
