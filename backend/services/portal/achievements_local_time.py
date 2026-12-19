"""Trophy rules that read the local clock: where an hour and a day start.

One pure function per rule that needs nothing but the plays of a player: they go in, a
progress value comes out, in any zone, with nothing written. Durations stay real seconds,
whatever the clock does on that day. The pass adds the day streak and the gourmet, which
also skip the pause days, and the lonely new year; the all-nighter and the king read more
rows, in ``playback_algorithms``.
"""
import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable
from datetime import date, datetime, timedelta, tzinfo
from typing import NamedTuple

from models.playback_stats import PlaybackSession
from services.instance_time import to_local
from services.portal.achievements_utils import _session_duration_seconds
from services.portal.play_streak import longest_streak

GOURMET = "secret_gourmet"
_MOVIE = "Movie"
_EPISODE = "Episode"
_FRIDAY, _SATURDAY, _SUNDAY = 4, 5, 6
_HORROR_GENRES = frozenset({"horror", "horreur"})
_ROMANCE_GENRES = frozenset({"romance"})
_FAMILY_GENRES = frozenset({"family", "familial", "famille"})
_SUMMER_GENRES = frozenset({"adventure", "aventure", "action"})
_SUMMER_MONTHS = (7, 8)
_HALLOWEEN = (10, 31)
_VALENTINE = (2, 14)
_CHRISTMAS_MONTH = 12
# No genre names a Christmas movie, neither here nor at the metadata source, so
# the title is what tells: in both languages, since the media server may give
# either. Matched on whole words, so a longer word starting the same is left out.
_CHRISTMAS_WORDS = frozenset({"noel", "reveillon", "christmas", "xmas", "santa"})
_WORD = re.compile(r"[a-z0-9]+")
_COUNTDOWN_MINUTES = ((23, 59), (0, 0), (0, 1))
_NEW_YEAR_DAYS = ((12, 31), (1, 1))

_INDECISIVE_MIN_ITEMS = 10
_INDECISIVE_MAX_SECONDS = 30 * 60
_SUNDAY_MIN_SECONDS = 6 * 3600
_BUTTERFLY_MIN_GENRES = 5
_TRIPLE_MIN_MOVIES = 3
_GOURMET_DAYS = 7
_SPEED_RUNNER_MIN_MOVIES = 5
_BINGE_MIN_EPISODES = 10
_MARATHON_MIN_SECONDS = 8 * 3600


class LocalPlay(NamedTuple):
    row: PlaybackSession
    at: datetime


def local_plays(rows: Iterable[PlaybackSession], zone: tzinfo) -> list[LocalPlay]:
    """The rows that have a start, each with that start on the clock of ``zone``.

    A row of selected columns passes too, as the year badges send: only a start
    is read here, and each rule reads what it needs of the row it is handed.
    """
    return [LocalPlay(row, to_local(row.started_at, zone)) for row in rows if row.started_at]


def _genres(row: PlaybackSession) -> list[str]:
    return [name.strip() for name in (row.genres or "").split(",") if name.strip()]


def _has_genre(row: PlaybackSession, wanted: frozenset[str]) -> bool:
    return any(name.lower() in wanted for name in _genres(row))


def _movie_of_genre(
    plays: Iterable[LocalPlay],
    genres: frozenset[str],
    on_day: Callable[[datetime], bool],
) -> int:
    """A movie of one of ``genres`` started on a day ``on_day`` accepts.

    Their descriptions all name a movie, so an episode of the right genre on the
    right day counts for nothing.
    """
    return int(any(
        on_day(at) and row.item_type == _MOVIE and _has_genre(row, genres)
        for row, at in plays
    ))


def _title_words(title: str | None) -> set[str]:
    """The words of a title, lowercase and stripped of their accents."""
    decomposed = unicodedata.normalize("NFKD", title or "")
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return set(_WORD.findall(plain.lower()))


def _easter_sunday(year: int) -> date:
    """Easter Sunday of ``year``, by the anonymous Gregorian computus.

    Written out rather than pulled from a package: the rule has not moved since
    1582, and one date a year does not pay for a dependency to keep up to date.
    """
    golden = year % 19
    century, year_of_century = divmod(year, 100)
    leap_centuries, century_rest = divmod(century, 4)
    correction = (century + 8) // 25
    shift = (century - correction + 1) // 3
    epact = (19 * golden + century - leap_centuries - shift + 15) % 30
    leap_years, year_rest = divmod(year_of_century, 4)
    sunday_shift = (32 + 2 * century_rest + 2 * leap_years - epact - year_rest) % 7
    adjust = (golden + 11 * epact + 22 * sunday_shift) // 451
    month, day = divmod(epact + sunday_shift - 7 * adjust + 114, 31)
    return date(year, month, day + 1)


def _rows_by_day(plays: Iterable[LocalPlay]) -> dict[date, list[PlaybackSession]]:
    days: dict[date, list[PlaybackSession]] = defaultdict(list)
    for row, at in plays:
        days[at.date()].append(row)
    return days


def _seconds(rows: Iterable[PlaybackSession]) -> int:
    return sum(_session_duration_seconds(row) for row in rows)


def _days_with_items(plays: Iterable[LocalPlay], item_type: str, minimum: int) -> int:
    """Days holding at least ``minimum`` different titles of ``item_type``."""
    days = _rows_by_day(play for play in plays if play.row.item_type == item_type)
    return sum(len({row.item_id for row in rows}) >= minimum for rows in days.values())


def night_watch(plays: list[LocalPlay]) -> int:
    return sum(at.hour < 5 for _, at in plays)


def early_bird(plays: list[LocalPlay]) -> int:
    return int(any(at.hour == 5 for _, at in plays))


def new_year(plays: list[LocalPlay]) -> int:
    return int(any((at.month, at.day, at.hour) == (1, 1, 0) for _, at in plays))


def friday_13(plays: list[LocalPlay]) -> int:
    return _movie_of_genre(
        plays, _HORROR_GENRES, lambda at: at.day == 13 and at.weekday() == _FRIDAY,
    )


def halloween(plays: list[LocalPlay]) -> int:
    return _movie_of_genre(
        plays, _HORROR_GENRES, lambda at: (at.month, at.day) == _HALLOWEEN,
    )


def valentine(plays: list[LocalPlay]) -> int:
    return _movie_of_genre(
        plays, _ROMANCE_GENRES, lambda at: (at.month, at.day) == _VALENTINE,
    )


def easter(plays: list[LocalPlay]) -> int:
    return _movie_of_genre(
        plays, _FAMILY_GENRES, lambda at: at.date() == _easter_sunday(at.year),
    )


def christmas(plays: list[LocalPlay]) -> int:
    """A movie whose title names Christmas, watched in December."""
    return int(any(
        at.month == _CHRISTMAS_MONTH and row.item_type == _MOVIE
        and not _CHRISTMAS_WORDS.isdisjoint(_title_words(row.item_name))
        for row, at in plays
    ))


def indecisive(plays: list[LocalPlay]) -> int:
    return int(any(
        len({row.item_id for row in rows}) >= _INDECISIVE_MIN_ITEMS
        and max(_session_duration_seconds(row) for row in rows) < _INDECISIVE_MAX_SECONDS
        for rows in _rows_by_day(plays).values()
    ))


def summer(plays: list[LocalPlay]) -> int:
    return _movie_of_genre(plays, _SUMMER_GENRES, lambda at: at.month in _SUMMER_MONTHS)


def ghost(plays: list[LocalPlay]) -> int:
    return int(any(1 <= at.hour < 4 for _, at in plays))


def countdown(plays: list[LocalPlay]) -> int:
    return int(any((at.hour, at.minute) in _COUNTDOWN_MINUTES for _, at in plays))


def sunday(plays: list[LocalPlay]) -> int:
    sundays = _rows_by_day(play for play in plays if play.at.weekday() == _SUNDAY)
    return int(any(_seconds(rows) >= _SUNDAY_MIN_SECONDS for rows in sundays.values()))


def butterfly(plays: list[LocalPlay]) -> int:
    return int(any(
        len({name for row in rows for name in _genres(row)}) >= _BUTTERFLY_MIN_GENRES
        for rows in _rows_by_day(plays).values()
    ))


def triple(plays: list[LocalPlay]) -> int:
    return int(_days_with_items(plays, _MOVIE, _TRIPLE_MIN_MOVIES) > 0)


def gourmet(plays: list[LocalPlay], paused: Collection[date] = frozenset()) -> int:
    noons = {at.date() for _, at in plays if at.hour == 12}
    return _GOURMET_DAYS if longest_streak(noons, paused) >= _GOURMET_DAYS else 0


def speed_runner(plays: list[LocalPlay]) -> int:
    return _days_with_items(plays, _MOVIE, _SPEED_RUNNER_MIN_MOVIES)


def binge_session(plays: list[LocalPlay]) -> int:
    """Days holding enough different episodes of one series."""
    episodes: dict[tuple[date, str], set[str]] = defaultdict(set)
    for row, at in plays:
        if row.item_type == _EPISODE and row.series_name is not None:
            episodes[(at.date(), row.series_name)].add(row.item_id)
    return sum(len(items) >= _BINGE_MIN_EPISODES for items in episodes.values())


def marathon_days(plays: list[LocalPlay]) -> int:
    return sum(
        _seconds(rows) >= _MARATHON_MIN_SECONDS
        for rows in _rows_by_day(plays).values()
    )


def max_weekend_plays(plays: list[LocalPlay]) -> int:
    """The most plays across one Saturday and the Sunday that follows."""
    weekends: dict[date, int] = defaultdict(int)
    for _, at in plays:
        weekday = at.weekday()
        if weekday in (_SATURDAY, _SUNDAY):
            weekends[at.date() - timedelta(days=weekday - _SATURDAY)] += 1
    return max(weekends.values(), default=0)


def new_year_rows(plays: list[LocalPlay]) -> list[PlaybackSession]:
    """The rows started on December 31 or January 1."""
    return [row for row, at in plays if (at.month, at.day) in _NEW_YEAR_DAYS]


LOCAL_TIME_RULES: dict[str, Callable[[list[LocalPlay]], int]] = {
    "night_watch": night_watch,
    "marathon_hours": marathon_days,
    "weekend_plays": max_weekend_plays,
    "speed_runner": speed_runner,
    "binge_session": binge_session,
    "secret_early_bird": early_bird,
    "secret_newyear": new_year,
    "secret_friday13": friday_13,
    "secret_halloween": halloween,
    "secret_valentine": valentine,
    "secret_easter": easter,
    "secret_christmas": christmas,
    "secret_indecisive": indecisive,
    "secret_summer": summer,
    "secret_ghost": ghost,
    "secret_countdown": countdown,
    "secret_sunday": sunday,
    "secret_butterfly": butterfly,
    "secret_triple": triple,
}
