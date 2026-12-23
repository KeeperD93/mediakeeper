"""Trophies of an hour, a festive day, a weekend or a run of days, on the clock of the instance."""
import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable
from datetime import date, datetime, time, timedelta

from services.instance_time import zone_is_chosen
from services.portal.play_streak import current_run, record_days
from services.portal.watch_days import watch_days

from ._player import MOVIE, Need, Player, Rule
from ._progress import Progress, once
from ._titles import genres_of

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
_NIGHT_ENDS = 5
_NOON = 12
_GOURMET_DAYS = 7


def _starts(player: Player, on: Callable[[datetime], bool]) -> Iterable[datetime]:
    """The plays started at a local moment ``on`` accepts."""
    return (play.started_at for play in player.dated if on(play.local_start))


def night_watch(player: Player) -> Progress:
    return Progress(list(_starts(player, lambda at: at.hour < _NIGHT_ENDS)))


def early_bird(player: Player) -> Progress:
    return once(_starts(player, lambda at: at.hour == _NIGHT_ENDS))


def new_year(player: Player) -> Progress:
    return once(_starts(player, lambda at: (at.month, at.day, at.hour) == (1, 1, 0)))


def countdown(player: Player) -> Progress:
    return once(_starts(player, lambda at: (at.hour, at.minute) in _COUNTDOWN_MINUTES))


def _movie_of_genre(player: Player, genres: frozenset[str], on_day: Callable[[datetime], bool]) -> Progress:
    """A movie of one of ``genres`` started on a day ``on_day`` accepts.

    Their descriptions all name a movie, so an episode of the right genre on the
    right day counts for nothing.
    """
    return once(
        play.started_at for play in player.dated
        if on_day(play.local_start) and play.item_type == MOVIE
        and any(name.lower() in genres for name in genres_of(play))
    )


def friday_13(player: Player) -> Progress:
    return _movie_of_genre(player, _HORROR_GENRES, lambda at: at.day == 13 and at.weekday() == _FRIDAY)


def halloween(player: Player) -> Progress:
    return _movie_of_genre(player, _HORROR_GENRES, lambda at: (at.month, at.day) == _HALLOWEEN)


def valentine(player: Player) -> Progress:
    return _movie_of_genre(player, _ROMANCE_GENRES, lambda at: (at.month, at.day) == _VALENTINE)


def easter(player: Player) -> Progress:
    return _movie_of_genre(player, _FAMILY_GENRES, lambda at: at.date() == easter_sunday(at.year))


def summer(player: Player) -> Progress:
    return _movie_of_genre(player, _SUMMER_GENRES, lambda at: at.month in _SUMMER_MONTHS)


def christmas(player: Player) -> Progress:
    """A movie whose title names Christmas, watched in December."""
    return once(
        play.started_at for play in player.dated
        if play.local_start.month == _CHRISTMAS_MONTH and play.item_type == MOVIE
        and not _CHRISTMAS_WORDS.isdisjoint(_title_words(play.item_name))
    )


def _title_words(title: str | None) -> set[str]:
    """The words of a title, lowercase and stripped of their accents."""
    decomposed = unicodedata.normalize("NFKD", title or "")
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return set(_WORD.findall(plain.lower()))


def easter_sunday(year: int) -> date:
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


def weekend_plays(player: Player) -> Progress:
    """The most plays across one Saturday and the Sunday that follows."""
    weekends: dict[date, int] = defaultdict(int)
    busiest = []
    for play in player.dated:
        weekday = play.local_start.weekday()
        if weekday in (_SATURDAY, _SUNDAY):
            saturday = play.local_start.date() - timedelta(days=weekday - _SATURDAY)
            weekends[saturday] += 1
            if weekends[saturday] > len(busiest):
                busiest.append(play.started_at)
    return Progress(busiest)


def _moments_of(player: Player, days: Iterable[date]) -> list[datetime]:
    """Each day as a moment: its first play, or its midnight when it only holds the end of one."""
    return [
        player.days[day][0].started_at if day in player.days else datetime.combine(day, time(), tzinfo=player.zone)
        for day in days
    ]


def _streak(player: Player, days: Collection[date]) -> Progress:
    """The run in progress and, once a zone is chosen, the best one: its tiers stay earned.

    Before that nothing changes: a tier is final, and these are not its days yet. The dates come
    from the best one all the same, as each length was given the first time it was reached.
    """
    today = player.now.astimezone(player.zone).date()
    record = _moments_of(player, record_days((day for day in days if day <= today), player.paused_days))
    run = current_run(days, today, player.paused_days)
    return Progress(record[:len(run)], record if zone_is_chosen(player.zone) else ())


def watched_days(player: Player) -> Progress:
    return _streak(player, watch_days(player.plays, player.zone))


def started_days(player: Player) -> Progress:
    """Faithful still counts the days a play started on, until its own rule comes."""
    return _streak(player, player.days.keys())


def gourmet(player: Player) -> Progress:
    """A play between noon and one for seven days in a row. All or nothing."""
    noons: dict[date, datetime] = {}
    for play in player.dated:
        if play.local_start.hour == _NOON:
            noons.setdefault(play.local_start.date(), play.started_at)
    seventh_days = record_days(noons, player.paused_days)[_GOURMET_DAYS - 1:]
    return once((noons[day] for day in seventh_days), steps=_GOURMET_DAYS)


_WITH_PAUSED_DAYS = frozenset({Need.PLAYS, Need.PAUSED_DAYS})
RULES = {
    "night_watch": Rule(night_watch, by_the_clock=True),
    "weekend_plays": Rule(weekend_plays, by_the_clock=True),
    "secret_early_bird": Rule(early_bird, by_the_clock=True),
    "secret_newyear": Rule(new_year, by_the_clock=True),
    "secret_friday13": Rule(friday_13, by_the_clock=True),
    "secret_halloween": Rule(halloween, by_the_clock=True),
    "secret_valentine": Rule(valentine, by_the_clock=True),
    "secret_easter": Rule(easter, by_the_clock=True),
    "secret_christmas": Rule(christmas, by_the_clock=True),
    "secret_summer": Rule(summer, by_the_clock=True),
    "secret_countdown": Rule(countdown, by_the_clock=True),
    "secret_gourmet": Rule(gourmet, _WITH_PAUSED_DAYS, by_the_clock=True),
    "streak_days": Rule(watched_days, _WITH_PAUSED_DAYS, by_the_clock=True),
    # By its id: it shares the condition of the Regular tiers, not their days.
    "secret_dedication": Rule(started_days, _WITH_PAUSED_DAYS, by_the_clock=True),
}
