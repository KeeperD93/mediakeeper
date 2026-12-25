"""When a year was watched: its days, the hours of its weeks, its months. On the clock of the instance."""
from collections import Counter, defaultdict
from datetime import date

from services.portal.trophy_rules import EPISODE, MOVIE, Player
from services.watch_hours import hour_start

from ._titles import TitleKey, Titles

_HOURS_A_DAY = 24
_DAYS_A_WEEK = 7
_MONTHS = range(1, 13)


def seconds_per_day(player: Player, year: int) -> list[int]:
    """One count per day of ``year``, January 1 first. A play is of the year it started in, whole: what
    goes on past New Year's Eve stays on that day."""
    first, last = date(year, 1, 1), date(year, 12, 31)
    days = [0] * ((last - first).days + 1)
    for day, watched in player.watched_on.items():
        days[(min(max(day, first), last) - first).days] += sum(seconds for seconds, _ in watched)
    return days


def seconds_per_hour(player: Player) -> list[list[int]]:
    """The hours of the days of the week, Monday first. An import does not say for certain at what time
    a play went on: it fills none, and there is no week at all when most of the time came from one."""
    week = [[0] * _HOURS_A_DAY for _ in range(_DAYS_A_WEEK)]
    per_hour: Counter[str] = Counter()
    imported = 0
    for play in player.plays:
        if play.imported:
            imported += sum((play.watched_by_hour or {}).values())
        else:
            per_hour.update(play.watched_by_hour or {})
    for hour, seconds in per_hour.items():
        at = player.on_clock(hour_start(hour))
        week[at.weekday()][at.hour] += seconds
    return week if per_hour.total() >= max(imported, 1) else []


def months_of(player: Player, days: list[int], year: int, titles: Titles) -> list[dict]:
    """The twelve months: time watched, titles finished, and the one most time went to. A title is of the
    month its play started in."""
    seconds: Counter[int] = Counter()
    for number, watched in enumerate(days):
        seconds[date.fromordinal(date(year, 1, 1).toordinal() + number).month] += watched
    finished: dict[tuple[int, str], set] = defaultdict(set)
    for play in player.finished:
        if play.local_start:
            finished[play.local_start.month, play.item_type].add(player.apart(play))
    watched_titles: dict[int, Counter[TitleKey]] = defaultdict(Counter)
    for play in player.dated:
        if play.watched_seconds and (key := TitleKey.of(play)):
            watched_titles[play.local_start.month][key] += play.watched_seconds
    return [
        {
            "month": month,
            "minutes": seconds[month] // 60,
            "movies": len(finished[month, MOVIE]),
            "episodes": len(finished[month, EPISODE]),
            "title": titles.line(_most_watched(watched_titles[month])) if watched_titles[month] else None,
        }
        for month in _MONTHS
    ]


def _most_watched(seconds: Counter[TitleKey]) -> TitleKey:
    """As the statistics rank titles: by the time spent on them, then by name."""
    return min(seconds, key=lambda key: (-seconds[key], key.name, key.item_id or ""))
